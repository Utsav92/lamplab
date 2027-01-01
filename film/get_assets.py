"""Fetch the CC0 furniture and textures used by the film from polyhaven.com."""
import json, pathlib, urllib.request

OUT = pathlib.Path(__file__).parent / "assets"
MODELS = ["sofa_02", "mid_century_lounge_chair", "modern_coffee_table_01", "steel_frame_shelves_01", "modern_wooden_cabinet",
          "potted_plant_01", "potted_plant_02", "potted_plant_04", "book_encyclopedia_set_01", "ceramic_vase_01",
          "modern_ceiling_lamp_01", "side_table_01", "gaming_console"]
TEXTURES = ["herringbone_parquet", "smoked_walnut_veneer", "grey_plaster", "concrete_wall_006", "fabric_pattern_07",
            "metal_plate", "fabric_leather_01"]


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "asset-fetch/1.0"}), timeout=120).read()


def save(url, path):
    if not path.exists() or not path.stat().st_size:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(get(url))


def main():
    for m in MODELS:
        try:
            f = json.loads(get("https://api.polyhaven.com/files/" + m))["gltf"]
            g = (f.get("2k") or f["1k"])["gltf"]
            d = OUT / "models" / m
            save(g["url"], d / (m + ".gltf"))
            for rel, v in g.get("include", {}).items():
                p = (d / rel).resolve()
                assert d.resolve() in p.parents, rel          # nothing may land outside its own folder
                save(v["url"], p)
            print("model", m, flush=True)
        except Exception as e:
            print("FAILED model", m, e, flush=True)
    for t in TEXTURES:
        try:
            f = json.loads(get("https://api.polyhaven.com/files/" + t))
            for key, name in (("Diffuse", "diff"), ("nor_dx", "nor"), ("arm", "arm")):
                save(f[key]["2k"]["jpg"]["url"], OUT / "textures" / t / (name + ".jpg"))
            print("texture", t, flush=True)
        except Exception as e:
            print("FAILED texture", t, e, flush=True)


main()
