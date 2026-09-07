"""Small deterministic compilers for reviewed source geometry and parameters."""
import hashlib
import math
from pathlib import Path

ROOT=Path(__file__).resolve().parent

def checked_source(relative_path, expected_sha256):
    path=(ROOT/relative_path).resolve()
    if not path.is_relative_to(ROOT/'upstream'):
        raise ValueError('Source must be inside upstream/')
    if hashlib.sha256(path.read_bytes()).hexdigest()!=expected_sha256:
        raise ValueError('Source hash mismatch: '+relative_path)
    return path

def compile_source(schema, doc):
    """Copy immutable BREP shapes; these entries have no shape parameters."""
    import Part
    result=[]
    for part in schema['source_parts']:
        path=checked_source(part['file'],part['sha256'])
        shape=Part.Shape()
        shape.read(str(path))
        if shape.isNull() or not shape.Solids or not shape.isValid() or not shape.isClosed() or shape.Volume<=0:
            raise ValueError('Source is not a valid closed solid: '+part['file'])
        if len(shape.Solids)!=part['solid_count'] or not math.isclose(shape.Volume,part['volume_mm3'],rel_tol=1e-8,abs_tol=1e-6):
            raise ValueError('Source geometry differs from pinned measurements')
        obj=doc.addObject('Part::Feature',part['id'])
        obj.Label=part['label']
        obj.Shape=shape
        result.append(obj)
    return result

def spacer_dimensions(schema):
    keys=['outer_diameter_in','inner_diameter_in','thickness_in']
    values=[]
    for key in keys:
        value=schema[key]
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<=0:
            raise ValueError(key+' must be a positive finite number')
        values.append(value*25.4)
    if values[0]<=values[1]:
        raise ValueError('Outer diameter must exceed inner diameter')
    return values

def compile_spacer(schema, doc):
    """Annulus reconstructed from the source's two sketch circles and pad."""
    import FreeCAD as App
    import Part
    outer,inner,thickness=spacer_dimensions(schema)
    center=App.Vector(outer/2,outer/2,0)
    shape=Part.makeCylinder(outer/2,thickness,center).cut(Part.makeCylinder(inner/2,thickness,center))
    obj=doc.addObject('Part::Feature','IdlerSpacer')
    obj.Label='Idler spacer'
    obj.Shape=shape
    return [obj]
