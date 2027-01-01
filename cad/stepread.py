"""Read the official full-assembly STEP with names, colours and placement (OpenCascade XCAF)."""
import pathlib
from OCP.STEPCAFControl import STEPCAFControl_Reader
from OCP.TDocStd import TDocStd_Document
from OCP.TCollection import TCollection_ExtendedString
from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorType
from OCP.TDataStd import TDataStd_Name
from OCP.TDF import TDF_Label
from OCP.TDF import TDF_LabelSequence
from OCP.TopLoc import TopLoc_Location
from OCP.Quantity import Quantity_Color
from OCP.IFSelect import IFSelect_RetDone

def name_of(label):
    a = TDataStd_Name()
    return a.Get().ToExtString() if label.FindAttribute(TDataStd_Name.GetID_s(), a) else "?"

def read(path):
    doc = TDocStd_Document(TCollection_ExtendedString("doc"))
    r = STEPCAFControl_Reader(); r.SetNameMode(True); r.SetColorMode(True)
    assert r.ReadFile(str(path)) == IFSelect_RetDone
    r.Transfer(doc)
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    ct = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
    return doc, st, ct

def color_of(ct, label, shape):
    c = Quantity_Color()
    for t in (XCAFDoc_ColorType.XCAFDoc_ColorSurf, XCAFDoc_ColorType.XCAFDoc_ColorGen):
        if ct.GetColor_s(label, t, c) or ct.GetColor(shape, t, c):
            return (c.Red(), c.Green(), c.Blue())
    return None

def walk(st, label, loc=TopLoc_Location(), path=()):
    """Yield (path of names, label of the prototype, placed shape) for every leaf."""
    ref = TDF_Label()
    if st.IsReference_s(label):
        st.GetReferredShape_s(label, ref)
        loc = loc.Multiplied(st.GetLocation_s(label))
    else:
        ref = label
    here = path + (name_of(ref),)
    if st.IsAssembly_s(ref):
        kids = TDF_LabelSequence(); st.GetComponents_s(ref, kids)
        for i in range(1, kids.Length() + 1):
            yield from walk(st, kids.Value(i), loc, here)
    else:
        yield here, ref, st.GetShape_s(ref).Moved(loc)

def leaves(path):
    doc, st, ct = read(path)
    roots = TDF_LabelSequence(); st.GetFreeShapes(roots)
    out = []
    for i in range(1, roots.Length() + 1):
        out += list(walk(st, roots.Value(i)))
    return doc, st, ct, out
