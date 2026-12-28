# -*- coding: utf-8 -*-
"""diag_materials.py —— 诊断：每个材质用了哪张贴图、覆盖在模型的哪个位置"""
import sys
import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:]
pmx = argv[0]


def log(*a):
    print("[diag]", *a)
    sys.stdout.flush()


for m in ("bl_ext.blender_org.mmd_tools", "mmd_tools"):
    if m not in bpy.context.preferences.addons:
        try:
            bpy.ops.preferences.addon_enable(module=m)
        except Exception:
            pass
        break

bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()

bpy.ops.mmd_tools.import_model(filepath=pmx, scale=0.08, clean_model=False,
                               remove_doubles=False, types={'MESH', 'ARMATURE', 'MORPHS'},
                               log_level='ERROR')

obj = next(o for o in bpy.context.scene.objects if o.type == 'MESH')
mesh = obj.data
mw = obj.matrix_world

# 按材质槽统计面片数量和位置
info = {}
for poly in mesh.polygons:
    idx = poly.material_index
    d = info.setdefault(idx, {"n": 0, "z": 0.0, "y": 0.0, "x": 0.0})
    c = mw @ poly.center
    d["n"] += 1
    d["z"] += c.z
    d["y"] += c.y
    d["x"] += c.x

log(f"物体 {obj.name}: {len(mesh.polygons)} 面, {len(obj.material_slots)} 个材质槽")
log(f"{'槽':>3} {'材质名':<22}{'面数':>7}  {'中心(z/y/x)':<26}贴图")
log("-" * 100)
for idx in sorted(info):
    d = info[idx]
    n = d["n"]
    mat = obj.material_slots[idx].material if idx < len(obj.material_slots) else None
    img = "-"
    node_types = []
    if mat and mat.node_tree:
        for node in mat.node_tree.nodes:
            node_types.append(node.type)
            if node.type == 'TEX_IMAGE' and node.image:
                img = node.image.name
    blend = getattr(mat, "surface_render_method", None) or getattr(mat, "blend_method", "-")
    log(f"{idx:>3} {mat.name if mat else '(空)':<22}{n:>7}  "
        f"({d['z']/n:6.3f}, {d['y']/n:6.3f}, {d['x']/n:6.3f})   {img}   blend={blend}")

# 找到整张脸的最高处附近用了哪些材质
log("")
log("=== 头部区域（z > 最高点 - 0.25m）的材质分布 ===")
zs = [(mw @ v.co).z for v in mesh.vertices]
zmax = max(zs)
head = {}
for poly in mesh.polygons:
    c = mw @ poly.center
    if c.z > zmax - 0.25:
        head[poly.material_index] = head.get(poly.material_index, 0) + 1
for idx, n in sorted(head.items(), key=lambda kv: -kv[1]):
    mat = obj.material_slots[idx].material if idx < len(obj.material_slots) else None
    log(f"  槽{idx:>3} {mat.name if mat else '(空)':<22} {n} 面")
