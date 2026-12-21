import json
from pathlib import Path
import shutil
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture
def release_root(tmp_path):
    from scripts.batch_data import LAYERS, load_batches

    root = tmp_path / 'collection'
    (root / 'import').mkdir(parents=True)
    shutil.copyfile(ROOT / 'import/batch-0.json', root / 'import/batch-0.json')
    entries, _, _, _ = load_batches(root / 'import')
    for entry_id, entry in entries.items():
        relative = Path('library') / LAYERS[entry['layer']] / entry_id
        directory = root / relative
        directory.mkdir(parents=True)
        shutil.copyfile(ROOT / relative / 'meta.yaml', directory / 'meta.yaml')
        (directory / 'source-overlap.json').write_text(json.dumps({
            'source_sha256': entry['sha256'],
            'objects': [{
                'source_object': 'SourceObject',
                'solid_count': 1,
                'intersecting_pairs': 0,
                'max_common_volume_mm3': 0,
            }],
        }))
    return root
