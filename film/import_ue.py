"""Run inside Unreal's editor (Python commandlet): textures, meshes and the four master materials."""
import json, pathlib, unreal

film = pathlib.Path(__file__).parent
job = json.load(open(film / "out/import.json"))
tools = unreal.AssetToolsHelpers.get_asset_tools()
lib = unreal.EditorAssetLibrary
ml = unreal.MaterialEditingLibrary


def import_file(src, dest, name):
    t = unreal.AssetImportTask()
    t.filename, t.destination_path, t.destination_name = src, dest, name
    t.automated, t.replace_existing, t.save = True, True, True
    tools.import_asset_tasks([t])
    return list(t.get_editor_property("imported_object_paths"))


only = [a for a in unreal.SystemLibrary.get_command_line().split() if a.startswith("-Only=")]
only = only[0][6:] if only else ""
import os
redo = os.environ.get("FILM_MESH", "")
if redo:
    lib.delete_directory("/Game/Film/Meshes/" + redo)
    only = "\0"

for name, src in job["textures"].items():
    if only and not name.startswith(only):
        continue
    import_file(src, "/Game/Film/Textures", name)
    tex = lib.load_asset("/Game/Film/Textures/%s" % name)
    if name.endswith("_nor"):
        tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
        tex.set_editor_property("srgb", False)
    elif name.endswith("_arm"):
        tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_MASKS)
        tex.set_editor_property("srgb", False)
    if name.startswith("P_"):
        tex.set_editor_property("mip_gen_settings", unreal.TextureMipGenSettings.TMGS_NO_MIPMAPS)
        tex.set_editor_property("never_stream", True)
    lib.save_loaded_asset(tex)

if not only or redo:
    for name, src in job["meshes"].items():
        if redo and name != redo:
            continue
        folder = "/Game/Film/Meshes/%s" % name
        import_file(src, folder, name)
        found = [p for p in lib.list_assets(folder) if isinstance(lib.load_asset(p), unreal.StaticMesh)]
        if not found:
            unreal.log_error("FILM no mesh from " + name)
            continue
        want = "%s/%s" % (folder, name)
        if found[0].split(".")[0] != want:
            lib.rename_asset(found[0].split(".")[0], want)
        mesh = lib.load_asset(want)
        b = mesh.get_bounding_box()
        unreal.log("FILMMESH %s %d min %.1f %.1f %.1f max %.1f %.1f %.1f" % (name, len(found), b.min.x, b.min.y, b.min.z, b.max.x, b.max.y, b.max.z))
        lib.save_directory(folder, only_if_is_dirty=False)


# ---------------- master materials
def material(name):
    path = "/Game/Film/Materials/" + name
    if lib.does_asset_exist(path):
        lib.delete_asset(path)
    return tools.create_asset(name, "/Game/Film/Materials", unreal.Material, unreal.MaterialFactoryNew())


def node(m, cls, **props):
    n = ml.create_material_expression(m, cls)
    for k, v in props.items():
        n.set_editor_property(k, v)
    return n


def link(a, b, pin="", out=""):
    if not ml.connect_material_expressions(a, out, b, pin):
        unreal.log_error("FILM link failed %s -> %s %s" % (a.get_name(), b.get_name(), pin))


def out_(n, prop, pin=""):
    if not ml.connect_material_property(n, pin, getattr(unreal.MaterialProperty, prop)):
        unreal.log_error("FILM property failed " + prop)


def finish(m):
    ml.recompile_material(m)
    lib.save_loaded_asset(m)


def vec(m, name, default):
    return node(m, unreal.MaterialExpressionVectorParameter, parameter_name=name, default_value=unreal.LinearColor(*default, 1))


def num(m, name, default):
    return node(m, unreal.MaterialExpressionScalarParameter, parameter_name=name, default_value=default)


def mul(m, a, b, out_a="", out_b=""):
    n = node(m, unreal.MaterialExpressionMultiply)
    link(a, n, "A", out_a)
    link(b, n, "B", out_b)
    return n


def lerp(m, a, b, alpha, out_a="", out_b=""):
    n = node(m, unreal.MaterialExpressionLinearInterpolate)
    link(a, n, "A", out_a)
    link(b, n, "B", out_b)
    link(alpha, n, "Alpha")
    return n


if not only:
    T = "/Game/Film/Textures/"
    wood = lib.load_asset(T + "smoked_walnut_veneer_diff")
    m = material("M_Surface")
    pos = node(m, unreal.MaterialExpressionWorldPosition)
    axes = []
    for axis, default in (("AxisA", (1, 0, 0)), ("AxisB", (0, 1, 0))):
        d = node(m, unreal.MaterialExpressionDotProduct)
        link(pos, d, "A")
        link(vec(m, axis, default), d, "B")
        axes.append(d)
    uv = node(m, unreal.MaterialExpressionAppendVector)
    link(axes[0], uv, "A")
    link(axes[1], uv, "B")
    size = mul(m, num(m, "Tile", 1.0), node(m, unreal.MaterialExpressionConstant, r=100.0))
    div = node(m, unreal.MaterialExpressionDivide)
    link(uv, div, "A")
    link(size, div, "B")

    def sample(pname, asset, stype):
        s = node(m, unreal.MaterialExpressionTextureSampleParameter2D, parameter_name=pname, texture=lib.load_asset(T + asset), sampler_type=stype)
        link(div, s, "UVs")
        return s

    base = sample("BaseTex", "smoked_walnut_veneer_diff", unreal.MaterialSamplerType.SAMPLERTYPE_COLOR)
    norm = sample("NormTex", "smoked_walnut_veneer_nor", unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL)
    arm = sample("ArmTex", "smoked_walnut_veneer_arm", unreal.MaterialSamplerType.SAMPLERTYPE_MASKS)
    use = num(m, "UseTex", 0.0)
    tint = vec(m, "Tint", (0.5, 0.5, 0.5))
    white = node(m, unreal.MaterialExpressionConstant3Vector, constant=unreal.LinearColor(1, 1, 1, 1))
    out_(mul(m, tint, lerp(m, white, base, use)), "MP_BASE_COLOR")
    rough = num(m, "Rough", 0.5)
    out_(mul(m, rough, lerp(m, node(m, unreal.MaterialExpressionConstant, r=1.0), arm, use, out_b="G")), "MP_ROUGHNESS")
    out_(num(m, "Metal", 0.0), "MP_METALLIC")
    flat = node(m, unreal.MaterialExpressionConstant3Vector, constant=unreal.LinearColor(0, 0, 1, 1))
    out_(lerp(m, flat, norm, use), "MP_NORMAL")
    out_(mul(m, vec(m, "Emissive", (0, 0, 0)), num(m, "EmissiveStrength", 0.0)), "MP_EMISSIVE_COLOR")
    finish(m)

    m = material("M_Glow")
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    out_(mul(m, vec(m, "Color", (1, 1, 1)), num(m, "Strength", 1.0)), "MP_EMISSIVE_COLOR")
    finish(m)

    m = material("M_Screen")
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    m.set_editor_property("two_sided", True)
    s = node(m, unreal.MaterialExpressionTextureSampleParameter2D, parameter_name="Tex", texture=wood)
    out_(mul(m, s, num(m, "Strength", 1.0)), "MP_EMISSIVE_COLOR")
    finish(m)

    m = material("M_Holo")
    m.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    m.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    m.set_editor_property("two_sided", True)
    m.set_editor_property("translucency_pass", unreal.MaterialTranslucencyPass.MTP_AFTER_DOF)
    s = node(m, unreal.MaterialExpressionTextureSampleParameter2D, parameter_name="Tex", texture=wood)
    out_(mul(m, mul(m, s, vec(m, "Color", (1, 1, 1))), num(m, "Strength", 1.0)), "MP_EMISSIVE_COLOR")
    out_(mul(m, s, num(m, "Opacity", 1.0), out_a="A"), "MP_OPACITY")
    finish(m)

lib.save_directory("/Game/Film", only_if_is_dirty=True)
unreal.log("FILM import done")
