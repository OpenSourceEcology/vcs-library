"""Fetch pinned public OSE wiki sources through the anonymous mirror API."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

BASE = 'http://127.0.0.1:8088'
WIKI = 'wiki.opensourceecology.org'
HEADERS = {'Host': WIKI, 'User-Agent': 'OSE-GVCS-library/0.1'}
MAX_BYTES = 40_000_000


class NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(NoRedirects())


def query(**params):
    url = BASE + '/api.php?' + urllib.parse.urlencode(dict(format='json', **params))
    with OPENER.open(urllib.request.Request(url, headers=HEADERS), timeout=45) as response:
        result = json.load(response)
    if 'error' in result:
        raise ValueError(result['error'])
    return result


def image_path(url):
    parsed = urllib.parse.urlsplit(url)
    decoded = urllib.parse.unquote(parsed.path)
    if (parsed.hostname != WIKI or not parsed.path.startswith('/images/')
            or any(segment in ('.', '..') for segment in decoded.split('/'))
            or any(ord(char) < 32 or char in '\\?#' for char in decoded)):
        raise ValueError('Unexpected file location')
    return parsed.path


def write_atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        staged = Path(stream.name)
        try:
            stream.write(data)
            stream.close()
            staged.replace(path)
        finally:
            staged.unlink(missing_ok=True)


def fetch_file(root, name, spec, *, lookup=query, open_url=OPENER.open):
    title = 'File:' + spec['source_file']
    result = lookup(action='query', titles=title, prop='imageinfo|revisions',
                    rvprop='ids|timestamp|content', rvslots='main',
                    iiprop='url|size|sha1|timestamp|user|extmetadata')
    page = next(iter(result['query']['pages'].values()))
    record = {'requested_title': title, 'local_filename': name, 'page': page}
    info = (page.get('imageinfo') or [{}])[0]
    if not info.get('url'):
        if spec.get('expected_missing') is True:
            return dict(record, status='missing')
        raise ValueError('Pinned source is missing: ' + title)
    if info['size'] > MAX_BYTES:
        raise ValueError('Asset exceeds the 40 MB limit: ' + title)
    request = urllib.request.Request(BASE + image_path(info['url']), headers=HEADERS)
    with open_url(request, timeout=90) as response:
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES or len(data) != info['size'] or hashlib.sha1(data).hexdigest() != info['sha1']:
        raise ValueError('Asset integrity mismatch: ' + title)
    digest = hashlib.sha256(data).hexdigest()
    if digest != spec.get('sha256'):
        raise ValueError(f'Asset SHA-256 mismatch: {title} (expected {spec.get("sha256")}, got {digest})')
    write_atomic(root / name, data)
    return dict(record, status='downloaded', sha256=digest, bytes=len(data))


def fetch(root, sources, titles):
    root.mkdir(parents=True, exist_ok=True)
    manifest = {
        'source_wiki': WIKI,
        'fetched_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'rightsinfo': query(action='query', meta='siteinfo', siprop='rightsinfo'),
        'files': [],
    }
    for name, spec in sources.items():
        manifest['files'].append(fetch_file(root, name, spec))
        time.sleep(.2)
    manifest['pages'] = query(action='query', titles='|'.join(titles), prop='revisions',
                              redirects=1, rvprop='ids|timestamp|user|content', rvslots='main')
    write_atomic(root / 'source-manifest.json', (json.dumps(manifest, indent=2) + '\n').encode())
    return manifest


def main():
    if sys.argv[1:] == ['--mirror-worker']:
        remote_dir, sources, pages = json.load(sys.stdin)
        manifest = fetch(Path(remote_dir), sources, pages)
        print(json.dumps(manifest))
        return
    target = Path(__file__).resolve().parents[1] / 'upstream/ose-wiki'
    if __package__:
        from .batch_data import load_batches
    else:
        from batch_data import load_batches

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--on-mirror', action='store_true', help='Use the mirror on this host')
    args = parser.parse_args()
    if not args.on_mirror:
        remote_host = os.environ.get('GVCS_MIRROR_SSH')
        remote_dir = os.environ.get('GVCS_MIRROR_DIR')
        if not remote_host or not remote_dir:
            parser.error('Set GVCS_MIRROR_SSH and GVCS_MIRROR_DIR, or use --on-mirror.')
    _, sources, pages, _ = load_batches()
    if args.on_mirror:
        manifest = fetch(target, sources, pages)
    else:
        worker = 'python3 -c ' + shlex.quote(Path(__file__).read_text()) + ' --mirror-worker'
        result = subprocess.run(
            ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=12', '--', remote_host, worker],
            input=json.dumps([remote_dir, sources, pages]), text=True, stdout=subprocess.PIPE,
            timeout=360, check=True,
        )
        manifest = json.loads(result.stdout)
        # Transfer only names derived locally from the batch IDs.
        names = [name for name, spec in sources.items() if spec.get('expected_missing') is not True]
        target.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target) as staging:
            subprocess.run(
                ['rsync', '-as', '--files-from=-', '--', remote_host + ':' + remote_dir + '/', staging + '/'],
                input='\n'.join(names) + '\n', text=True, check=True,
            )
            for name in names:
                data = (Path(staging) / name).read_bytes()
                if hashlib.sha256(data).hexdigest() != sources[name]['sha256']:
                    raise ValueError('Transferred source SHA-256 mismatch: ' + name)
                write_atomic(target / name, data)
        write_atomic(target / 'source-manifest.json', (json.dumps(manifest, indent=2) + '\n').encode())
    print('Fetched', len(manifest['files']), 'file records and',
          len(manifest['pages']['query']['pages']), 'wiki page records')


if __name__ == '__main__':
    main()
