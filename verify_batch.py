# -*- coding: utf-8 -*-
"""
verify_batch.py —— 批量回读验证一整个目录里的 FBX

用法:
  blender --background --python verify_batch.py -- <fbx目录>
  blender --background --python verify_batch.py -- <fbx目录> --render
  blender --background --python verify_batch.py -- <fbx目录> --filter=派蒙,可莉

不加 --render 只出数据表（每个约 1~2 秒）；加了则每个额外渲染一张正面预览图（每张约 30 秒）。
"""
import sys
import os
import math

import bpy
from mathutils import Vector


def log(*a):
    print("[batch]", *a)
    sys.stdout.flush()


argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
positional = [a for a in argv if not a.startswith("--")]
flags = {a for a in argv if a.startswith("--")}

src_dir = positional[0]
render = "--render" in flags
filter_keys = None
for a in flags:
    if a.startswith("--filter="):
        filter_keys = [s.strip() for s in a.split("=", 1)[1].split(",") if s.strip()]


def clear_scene():
    if bpy.context.object and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    for coll in (bpy.data.meshes, bpy.data.armatures, bpy.data.materials,
                 bpy.data.images, bpy.data.actions, bpy.data.cameras, bpy.data.lights):
        for item in list(coll):
            if item.users == 0:
                try:
                    coll.remove(item)
                except Exception:
                    pass
    try:
        bpy.data.orphans_purge(do_recursive=True)
    except Exception:
        pass


def setup_render_scene(center, size):
    """摆好灯光和相机，返回相机物体"""
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 24
    scene.cycles.device = 'CPU'
    try:
        scene.cycles.use_denoising = True
    except Exception:
        pass
    scene.render.resolution_x = 600
    scene.render.resolution_y = 820
    scene.render.image_settings.file_format = 'PNG'
    try:
        scene.view_settings.view_transform = 'Standard'
    except Exception:
        pass

    world = bpy.data.worlds.new("W")
    scene.world = world
    bg = next((n for n in world.node_tree.nodes if n.type == 'BACKGROUND'), None)
    if bg is not None:
        bg.inputs[0].default_value = (0.22, 0.23, 0.26, 1)
        bg.inputs[1].default_value = 1.0

    # 灯光能量偏保守：Standard 视图变换没有高光滚降，能量一高浅色皮肤就爆成纯白，
    # 眼睛那种细线会被冲掉，看起来像"贴图丢了"，其实只是过曝
    for name, energy, loc, sz in (
            ("Key", 360, Vector((-2.2, -3.0, 2.4)), 3.0),
            ("Fill", 130, Vector((2.6, -2.4, 1.0)), 4.0),
            ("Rim", 240, Vector((0.5, 3.2, 2.2)), 3.0)):
        lamp = bpy.data.objects.new(name, bpy.data.lights.new(name + "L", 'AREA'))
        lamp.data.energy = energy
        lamp.data.size = sz
        lamp.location = center + loc
        bpy.context.collection.objects.link(lamp)
        lamp.rotation_euler = (center - lamp.location).to_track_quat('-Z', 'Y').to_euler()

    cam_data = bpy.data.cameras.new("Cam")
    cam_data.lens = 50
    cam_data.sensor_fit = 'VERTICAL'
    cam_data.sensor_height = 24
    cam = bpy.data.objects.new("Cam", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam
    return cam, cam_data


# ---------------------------------------------------------------- 收集文件
files = []
for root, _dirs, names in os.walk(src_dir):
    for n in names:
        if n.lower().endswith(".fbx"):
            files.append(os.path.join(root, n))
files.sort()
if filter_keys:
    files = [f for f in files if any(k in os.path.basename(f) for k in filter_keys)]

log(f"待检查: {len(files)} 个 FBX")

rows = []
for i, fbx in enumerate(files, 1):
    name = os.path.relpath(fbx, src_dir)
    log(f"--- [{i}/{len(files)}] {name}")

    clear_scene()
    try:
        bpy.ops.import_scene.fbx(filepath=fbx)
    except Exception as e:
        log("  导入失败:", repr(e))
        rows.append(dict(name=name, err=repr(e)))
        continue

    meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
    arms = [o for o in bpy.context.scene.objects if o.type == 'ARMATURE']

    verts = sum(len(o.data.vertices) for o in meshes)
    polys = sum(len(o.data.polygons) for o in meshes)
    bones = len(arms[0].data.bones) if arms else 0
    vgroups = max((len(o.vertex_groups) for o in meshes), default=0)
    shapes = max((len(o.data.shape_keys.key_blocks) for o in meshes if o.data.shape_keys), default=0)

    mats = set()
    for o in meshes:
        for slot in o.material_slots:
            if slot.material:
                mats.add(slot.material)
    tex_mats = sum(
        1 for m in mats
        if m.node_tree and any(n.type == 'TEX_IMAGE' and n.image for n in m.node_tree.nodes))

    pts = []
    for o in meshes:
        for c in o.bound_box:
            pts.append(o.matrix_world @ Vector(c))
    if pts:
        zs = [p.z for p in pts]
        xs = [p.x for p in pts]
        height = max(zs) - min(zs)
        width = max(xs) - min(xs)
        low = min(zs)
    else:
        height = width = low = 0.0

    row = dict(name=name, verts=verts, polys=polys, bones=bones, vgroups=vgroups,
               shapes=shapes, tex_mats=tex_mats, mats=len(mats),
               height=height, width=width, low=low,
               mb=os.path.getsize(fbx) / 1024 / 1024)
    rows.append(row)

    flags_txt = []
    if bones == 0:
        flags_txt.append("⚠️无骨骼")
    if vgroups == 0:
        flags_txt.append("⚠️无顶点组")
    if tex_mats == 0:
        flags_txt.append("⚠️无贴图")
    if height < 0.5 or height > 4:
        flags_txt.append(f"⚠️尺寸异常({height:.2f}m)")

    log(f"  顶点 {verts}  面 {polys}  骨骼 {bones}  顶点组 {vgroups}  "
        f"形变键 {shapes}  材质 {tex_mats}/{len(mats)}带贴图  "
        f"高 {height:.3f}m  " + (" ".join(flags_txt) if flags_txt else "✅"))

    if render and pts:
        center = Vector(((min(p.x for p in pts) + max(p.x for p in pts)) / 2,
                         (min(p.y for p in pts) + max(p.y for p in pts)) / 2,
                         (min(zs) + max(zs)) / 2))
        size = Vector((width, 0, height))
        cam, cam_data = setup_render_scene(center, size)
        vfov = 2 * math.atan(cam_data.sensor_height / 2 / cam_data.lens)
        dist = (max(height, width) / 2) / math.tan(vfov / 2) * 1.25
        d = Vector((0.0, -1.0, 0.10)).normalized()
        cam.location = center + d * dist
        cam.rotation_euler = (center - cam.location).to_track_quat('-Z', 'Y').to_euler()
        out = os.path.join(src_dir, os.path.splitext(name)[0] + "_preview.png")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        bpy.context.scene.render.filepath = out
        bpy.ops.render.render(write_still=True)
        log("  预览图:", os.path.basename(out))

# ---------------------------------------------------------------- 汇总表
log("")
log("=" * 130)
log(f"{'模型':<22}{'顶点':>8}{'面':>8}{'骨骼':>6}{'顶点组':>7}{'形变键':>7}"
    f"{'材质(带图)':>11}{'高(m)':>8}{'MB':>7}  状态")
log("-" * 130)
bad = []
for r in rows:
    if 'err' in r:
        log(f"{r['name']:<22}  导入失败: {r['err']}")
        bad.append(r['name'])
        continue
    problems = []
    if r['bones'] == 0:
        problems.append("无骨骼")
    if r['vgroups'] == 0:
        problems.append("无顶点组")
    if r['tex_mats'] == 0:
        problems.append("无贴图")
    if r['height'] < 0.5 or r['height'] > 4:
        problems.append(f"尺寸异常{r['height']:.2f}m")
    status = ("⚠️ " + ", ".join(problems)) if problems else "✅"
    if problems:
        bad.append(r['name'])
    log(f"{r['name']:<22}{r['verts']:>8}{r['polys']:>8}{r['bones']:>6}{r['vgroups']:>7}"
        f"{r['shapes']:>7}{r['tex_mats']:>6}/{r['mats']:<4}{r['height']:>8.3f}{r['mb']:>7.2f}  {status}")
log("-" * 130)
ok = len(rows) - len(bad)
log(f"合计 {len(rows)} 个：正常 {ok}，有问题 {len(bad)}")
if bad:
    log("有问题的模型:", bad)
