"""Read and validate the local GVCS import batches."""
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
ID = re.compile(r'[a-z][a-z0-9]*(?:_[a-z0-9]+)*')
BUNDLE_ID = re.compile(r'[a-z][a-z0-9]*(?:-[a-z0-9]+)*')
SHA256 = re.compile(r'[0-9a-f]{64}')
LAYERS = {'part': 'parts', 'assembly': 'assemblies'}
OVERLAP_TOLERANCE_IN3 = 0.001


def local_filename(item):
    entry_id = item['id']
    if not isinstance(entry_id, str) or not ID.fullmatch(entry_id):
        raise ValueError(f'Invalid import ID: {entry_id!r}')
    extension = item.get('extension', 'FCStd')
    if extension not in ('FCStd', 'zip', 'pdf'):
        raise ValueError(f'Invalid archive extension for {entry_id}: {extension!r}')
    return entry_id.replace('_', '-') + '.' + extension


def wiki_name(value):
    # Titles are API values. A pipe would inject an additional title.
    if (not isinstance(value, str) or not value.strip()
            or any(ord(char) < 32 or char == '|' for char in value)):
        raise ValueError(f'Invalid wiki name: {value!r}')
    return value


def load_batches(directory=ROOT / 'import', *, batch=None):
    paths = sorted(directory.glob('batch-*.json'))
    if batch is not None:
        paths = [path for path in paths if path.stem == batch]
    if not paths:
        raise ValueError(f'No import batches found in {directory} for {batch or "all batches"}')

    entries, sources, pages, bundles = {}, {}, {}, {}
    for path in paths:
        data = json.loads(path.read_text(encoding='utf-8'))
        selection = data.get('geometry_selection', 'visible_top')
        if selection not in ('visible', 'visible_top'):
            raise ValueError(f'Invalid geometry selection in {path.name}: {selection!r}')
        for is_entry, items in ((True, data['entries']), (False, data.get('artifacts', []))):
            for item in items:
                filename = local_filename(item)
                eid = item['id']
                if filename in sources or any(source['id'] == eid for source in sources.values()):
                    raise ValueError(f'Duplicate import ID: {eid}')
                wiki_name(item['source_file'])
                digest = item.get('sha256')
                if item.get('expected_missing') is True and not is_entry:
                    if digest is not None or item.get('extract'):
                        raise ValueError(f'Expected missing artifact cannot have a pin or geometry: {eid}')
                elif not isinstance(digest, str) or not SHA256.fullmatch(digest):
                    raise ValueError(f'Invalid SHA-256 pin for {eid}')
                if is_entry:
                    if ('extension' in item or 'expected_missing' in item
                            or item['layer'] not in LAYERS):
                        raise ValueError(f'Invalid library entry: {eid}')
                    for field in ('title', 'family', 'variant', 'why', 'risk'):
                        if not isinstance(item.get(field), str) or (field != 'risk' and not item[field].strip()):
                            raise ValueError(f'Invalid {field} for {eid}')
                    pages[wiki_name(item['wiki_page'])] = None
                    mode = item.get('geometry_mode', 'fixed_source_geometry')
                    if (mode != 'fixed_source_geometry'
                            and (mode != 'parametric_reconstruction' or item['layer'] != 'part')):
                        raise ValueError(f'Invalid geometry mode for {eid}: {mode!r}')
                    if 'source_intersections' in item and (
                        item['source_intersections'] != 'review'
                        or item['layer'] != 'assembly' or mode != 'fixed_source_geometry'
                    ):
                        raise ValueError(f'Source intersections can only be reviewed for fixed-source assemblies: {eid}')
                    entries[eid] = {**item, 'geometry_mode': mode}
                extracts = is_entry or item.get('extract') is True
                if extracts and not filename.endswith('.FCStd'):
                    raise ValueError(f'Geometry extraction requires FCStd: {eid}')
                sources[filename] = {**item, 'geometry_selection': selection if extracts else None}
        for title in data.get('pages', []):
            pages[wiki_name(title)] = None
        for name, titles in data.get('evidence_bundles', {}).items():
            if not BUNDLE_ID.fullmatch(name) or name in bundles:
                raise ValueError(f'Invalid or duplicate evidence bundle: {name!r}')
            bundles[name] = titles
            for title in titles:
                pages[wiki_name(title)] = None
    return entries, sources, list(pages), bundles
