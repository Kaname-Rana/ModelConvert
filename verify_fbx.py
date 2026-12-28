# -*- coding: utf-8 -*-
"""
verify_fbx.py —— 把导出的 FBX 重新导入空场景，统计并渲染预览图
用法: blender --background --python verify_fbx.py -- <model.fbx> <输出目录>
"""
import sys
import os
import math

import bpy
from mathutils import Vector


def log(*a):
    print("[verify]", *a)
    sys.stdout.flush()


argv = sys.argv[sys.argv.index("--") + 1:]
fbx_path = argv[0]
out_dir = argv[1] if len(argv) > 1 else os.path.dirname(os.path.abspath(fbx_path))
os.makedirs(out_dir, exist_ok=True)

# ---------- 清空场景 ----------
bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete()

# ---------- 导入 FBX ----------
log("导入:", fbx_path)
bpy.ops.import_scene.fbx(filepath=fbx_path)
log("导入完成")

meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
arms = [o for o in bpy.context.scene.objects if o.type == 'ARMATURE']
others = [o for o in bpy.context.scene.objects if o.type not in ('MESH', 'ARMATURE')]

verts = sum(len(o.data.vertices) for o in meshes)
polys = sum(len(o.data.polygons) for o in meshes)
tri_est = sum(sum(len(p.vertices) - 2 for p in o.data.polygons) for o in meshes)

log(f"网格物体: {len(meshes)}   其他物体: {len(others)}")
log(f"顶点: {verts}   面: {polys}   三角面(估算): {tri_est}")
log(f"骨架: {len(arms)}" + (f"   骨骼数: {len(arms[0].data.bones)}" if arms else ""))

# ---------- 顶点组 / 蒙皮 ----------
for o in meshes[:3]:
    vg = len(o.vertex_groups)
    mods = [m.type for m in o.modifiers]
    log(f"  {o.name}: 顶点组 {vg}, 修改器 {mods}, UV 层 {len(o.data.uv_layers)}")

# ---------- 形变键(morph) ----------
sk_info = []
for o in meshes:
    sk = o.data.shape_keys
    if sk:
        sk_info.append((o.name, len(sk.key_blocks)))
if sk_info:
    for name, n in sk_info:
        log(f"  形变键: {name} -> {n} 个")
else:
    log("  形变键: 无")

# ---------- 材质与贴图 ----------
log("材质:")
mat_with_img = 0
for mat in bpy.data.materials:
    img = None
    if mat.node_tree:
        for n in mat.node_tree.nodes:
            if n.type == 'TEX_IMAGE' and n.image:
                img = n.image.name
                break
    if img:
        mat_with_img += 1
    log(f"  {mat.name}: 贴图={'有(' + img + ')' if img else '无'}")
log(f"材质带贴图: {mat_with_img}/{len(bpy.data.materials)}")
log(f"已载入图像: {len(bpy.data.images)} -> {[i.name for i in bpy.data.images][:12]}")

# ---------- 包围盒 ----------
pts = []
for o in meshes:
    for c in o.bound_box:
        pts.append(o.matrix_world @ Vector(c))
if not pts:
    log("没有网格，无法渲染")
    sys.exit(1)

xs = [p.x for p in pts]
ys = [p.y for p in pts]
zs = [p.z for p in pts]
lo = Vector((min(xs), min(ys), min(zs)))
hi = Vector((max(xs), max(ys), max(zs)))
size = hi - lo
center = (hi + lo) / 2
log(f"包围盒: 宽 {size.x:.3f}  深 {size.y:.3f}  高 {size.z:.3f}")
log(f"最低点 z = {lo.z:.4f}")

# ---------- 场景设置 ----------
scene = bpy.context.scene
scene.render.engine = 'CYCLES'
scene.cycles.samples = 32
try:
    scene.cycles.use_denoising = True
except Exception:
    pass
try:
    scene.cycles.device = 'CPU'
except Exception:
    pass
scene.render.resolution_x = 720
scene.render.resolution_y = 1000
scene.render.image_settings.file_format = 'PNG'
try:
    scene.view_settings.view_transform = 'Standard'
except Exception:
    pass

world = bpy.data.worlds.new("W")
scene.world = world
# 按类型找背景节点：中文界面下节点名不叫 "Background"，用名字取会 KeyError
bg = next((n for n in world.node_tree.nodes if n.type == 'BACKGROUND'), None)
if bg is not None:
    bg.inputs[0].default_value = (0.22, 0.23, 0.26, 1)
    bg.inputs[1].default_value = 1.0
else:
    log("警告: 世界节点里没有 BACKGROUND 节点")

# 灯光
# 灯光能量偏保守：Standard 视图变换没有高光滚降，能量一高浅色皮肤就爆成纯白，
# 看起来像"贴图丢了"，其实只是过曝
key = bpy.data.objects.new("Key", bpy.data.lights.new("KeyL", 'AREA'))
key.data.energy = 360
key.data.size = 3.0
key.location = center + Vector((-2.2, -3.0, 2.4))
bpy.context.collection.objects.link(key)
key.rotation_euler = (center - key.location).to_track_quat('-Z', 'Y').to_euler()

fill = bpy.data.objects.new("Fill", bpy.data.lights.new("FillL", 'AREA'))
fill.data.energy = 130
fill.data.size = 4.0
fill.location = center + Vector((2.6, -2.4, 1.0))
bpy.context.collection.objects.link(fill)
fill.rotation_euler = (center - fill.location).to_track_quat('-Z', 'Y').to_euler()

rim = bpy.data.objects.new("Rim", bpy.data.lights.new("RimL", 'AREA'))
rim.data.energy = 240
rim.data.size = 3.0
rim.location = center + Vector((0.5, 3.2, 2.2))
bpy.context.collection.objects.link(rim)
rim.rotation_euler = (center - rim.location).to_track_quat('-Z', 'Y').to_euler()

# 相机
cam_data = bpy.data.cameras.new("Cam")
cam_data.lens = 50
cam_data.sensor_fit = 'VERTICAL'
cam_data.sensor_height = 24
cam = bpy.data.objects.new("Cam", cam_data)
bpy.context.collection.objects.link(cam)
scene.camera = cam

vfov = 2 * math.atan(cam_data.sensor_height / 2 / cam_data.lens)
dist = (max(size.z, size.x) / 2) / math.tan(vfov / 2) * 1.25

VIEWS = {
    "front": Vector((0.0, -1.0, 0.10)),
    "back": Vector((0.0, 1.0, 0.10)),
    "three_quarter": Vector((-0.75, -0.75, 0.25)),
}

base = os.path.splitext(os.path.basename(fbx_path))[0]
made = []

if "--no-render" in argv:
    log("跳过渲染（--no-render）")
else:
    for name, d in VIEWS.items():
        d = d.normalized()
        cam.location = center + d * dist
        cam.rotation_euler = (center - cam.location).to_track_quat('-Z', 'Y').to_euler()
        out = os.path.join(out_dir, f"{base}_preview_{name}.png")
        scene.render.filepath = out
        bpy.ops.render.render(write_still=True)
        log("渲染完成:", out, f"({os.path.getsize(out)/1024:.0f} KB)")
        made.append(out)

log("全部完成")
