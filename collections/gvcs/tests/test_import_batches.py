import hashlib
import io
import json
from pathlib import Path
import shutil

import pytest

from scripts.batch_data import LAYERS, ROOT, load_batches, local_filename
from scripts.fetch_sources import fetch_file, image_path
from scripts.seed_library import seed

SOURCE = ROOT / 'upstream/ose-wiki'


def sample_entry(**changes):
    return {
        'id': 'sample_entry', 'layer': 'assembly', 'title': 'Example title',
        'variant': 'Source variant', 'family': 'Example family', 'why': 'Source description',
        'risk': '', 'wiki_page': 'Example page', 'source_file': 'Exact Name+123.fcstd',
        'sha256': 'a' * 64, **changes,
    }


def write_batch(directory, *entries, name='batch-1'):
    (directory / f'{name}.json').write_text(json.dumps({'entries': entries}))


def test_loads_both_batches_and_preserves_legacy_requests():
    entries, sources, pages, _ = load_batches()
    legacy_entries, legacy_sources, legacy_pages, _ = load_batches(batch='batch-0')
    assert len(entries) == 45
    assert len(legacy_entries) == 8
    assert len(sources) == 49

    manifest = json.loads((SOURCE / 'source-manifest.json').read_text())
    assert {filename: ('File:' + entry['source_file'], entry.get('sha256'))
            for filename, entry in sources.items()} == {
        row['local_filename']: (row['requested_title'], row.get('sha256'))
        for row in manifest['files']
    }
    fetched_pages = {row['title'] for row in manifest['pages']['query']['pages'].values()}
    assert set(legacy_pages) <= fetched_pages
    assert set(legacy_sources) <= set(sources)
    assert set(legacy_pages) <= set(pages)


def test_local_filename_uses_id_only(tmp_path):
    write_batch(tmp_path, sample_entry(source_file='../odd name+*.fcstd'))
    entries, sources, _, _ = load_batches(tmp_path)
    assert local_filename(entries['sample_entry']) == 'sample-entry.FCStd'
    assert set(sources) == {'sample-entry.FCStd'}
    assert sources['sample-entry.FCStd']['source_file'] == '../odd name+*.fcstd'


@pytest.mark.parametrize('entry_id', ['../sample', 'nested/sample', 'x\\y', 'a-b',
                                      'UPPER', 'a__b', 'a\n', ' a', 'a.json', ''])
def test_rejects_unsafe_or_noncanonical_ids(tmp_path, entry_id):
    write_batch(tmp_path, sample_entry(id=entry_id))
    with pytest.raises(ValueError, match='Invalid import ID'):
        load_batches(tmp_path)


@pytest.mark.parametrize('changes, message', [
    ({'extension': '../FCStd'}, 'Invalid archive extension'),
    ({'extension': 'pdf'}, 'Invalid library entry'),
    ({'sha256': 'not-a-pin'}, 'Invalid SHA-256 pin'),
    ({'wiki_page': 'Page one|Page two'}, 'Invalid wiki name'),
    ({'source_file': 'One.fcstd|Two.fcstd'}, 'Invalid wiki name'),
    ({'layer': 'part', 'source_intersections': 'review'}, 'fixed-source assemblies'),
    ({'geometry_mode': 'parametric_reconstruction'}, 'Invalid geometry mode'),
    ({'source_intersections': 'ignore'}, 'fixed-source assemblies'),
])
def test_rejects_invalid_import_fields(tmp_path, changes, message):
    write_batch(tmp_path, sample_entry(**changes))
    with pytest.raises(ValueError, match=message):
        load_batches(tmp_path)


def test_rejects_duplicate_ids_across_batches(tmp_path):
    write_batch(tmp_path, sample_entry(), name='batch-0')
    write_batch(tmp_path, sample_entry())
    with pytest.raises(ValueError, match='Duplicate import ID'):
        load_batches(tmp_path)


def test_batch_zero_reseeds_all_checked_in_entry_files_byte_for_byte(tmp_path):
    shutil.copytree(ROOT / 'import', tmp_path / 'import')
    seed(tmp_path, SOURCE, batch='batch-0')
    legacy_entries, _, _, _ = load_batches(batch='batch-0')
    assert len(list((tmp_path / 'library').glob('*/*'))) == len(legacy_entries) == 8
    for eid, entry in legacy_entries.items():
        relative = Path('library') / LAYERS[entry['layer']] / eid
        for name in ('compiler.py', 'expect.yaml', 'meta.yaml', 'schema.py'):
            assert (tmp_path / relative / name).read_bytes() == (ROOT / relative / name).read_bytes()
    for bundle in (ROOT / 'evidence/bundles').glob('*.json'):
        relative = bundle.relative_to(ROOT)
        assert (tmp_path / relative).read_bytes() == bundle.read_bytes()


def test_readme_lists_all_batch_entries():
    entries, _, _, _ = load_batches()
    readme = (ROOT / 'README.md').read_text(encoding='utf-8')
    assert f'import batches define {len(entries)} sourced entries' in readme
    table = [line for line in readme.splitlines() if line.startswith('| `')]
    expected = []
    for entry in entries.values():
        kind = ('Parametric part' if entry['geometry_mode'] == 'parametric_reconstruction'
                else 'Fixed source ' + entry['layer'])
        expected.append(f"| `{entry['id']}` | {kind} | {entry['title']} |")
    assert table == expected


def test_sha256_mismatch_never_writes_and_valid_retry_is_repeatable(tmp_path):
    good = b'verified CAD'
    changed = b'different CAD'
    spec = sample_entry(sha256=hashlib.sha256(good).hexdigest())
    filename = local_filename(spec)
    target = tmp_path / filename

    def download(data):
        def lookup(**params):
            assert params['titles'] == 'File:Exact Name+123.fcstd'
            info = {'url': 'https://wiki.opensourceecology.org/images/Exact_Name%2B123.fcstd',
                    'size': len(data), 'sha1': hashlib.sha1(data).hexdigest()}
            return {'query': {'pages': {'1': {'imageinfo': [info]}}}}

        def open_url(request, *, timeout):
            assert request.full_url == 'http://127.0.0.1:8088/images/Exact_Name%2B123.fcstd'
            assert request.get_header('Host') == 'wiki.opensourceecology.org'
            return io.BytesIO(data)

        return fetch_file(tmp_path, filename, spec, lookup=lookup, open_url=open_url)

    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        download(changed)
    assert not target.exists()
    assert download(good) == download(good)
    with pytest.raises(ValueError, match='SHA-256 mismatch'):
        download(changed)
    assert target.read_bytes() == good


@pytest.mark.parametrize('url', [
    'https://wiki.opensourceecology.org.example.org/images/a',
    'https://wiki.opensourceecology.org/api.php',
    'https://wiki.opensourceecology.org/images/%2e%2e/api.php',
    'https://wiki.opensourceecology.org/images/a%5cb',
])
def test_rejects_unexpected_mirror_image_locations(url):
    with pytest.raises(ValueError, match='Unexpected file location'):
        image_path(url)
