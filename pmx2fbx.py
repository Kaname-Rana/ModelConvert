# -*- coding: utf-8 -*-
"""
pmx2fbx.py —— PMX/PMD -> FBX 批处理转换器（在 Blender 里跑）

单个文件:
  blender --background --python pmx2fbx.py -- "D:/m/LiBai.pmx" "D:/out/LiBai.fbx"
整个目录:
  blender --background --python pmx2fbx.py -- "D:/m" "D:/out"
可选参数(放在最后):
  --scale=0.08        单位换算，默认 0.08
  --embed             把贴图塞进 FBX（单文件），默认是复制到 FBX 同目录的 .fbm 文件夹
  --keep-materials    保留 MMD 原始节点材质（默认会换成 Principled BSDF，贴图才能带进 FBX）
  --physics           连物理刚体一起导入（默认不导，FBX 里也用不上）
  --verbose           打印 mmd_tools 的完整 INFO 日志（默认只报错）

依赖: Blender 4.2+ 与 MMD Tools 扩展（pmx2fbx-tool/setup_mmd_tools.py 负责装）
"""

import sys
import os
import glob
import time
import warnings

import bpy

# Blender 5.x 里 use_nodes 之类会报 DeprecationWarning，刷屏但无害
warnings.filterwarnings("ignore", category=DeprecationWarning)

MMD_MODULES = ("bl_ext.blender_org.mmd_tools",
               "bl_ext.user_default.mmd_tools",
               "mmd_tools")


def log(*a):
    print("[pmx2fbx]", *a)
    sys.stdout.flush()


# --------------------------------------------------------------------------
# 基础工具
# --------------------------------------------------------------------------

def ensure_mmd_tools():
    for name in MMD_MODULES:
        if name in bpy.context.preferences.addons:
            return name
    for name in MMD_MODULES:
        try:
            bpy.ops.preferences.addon_enable(module=name)
        except Exception:
            continue
        if name in bpy.context.preferences.addons:
            return name
    raise RuntimeError("MMD Tools 没启用，先跑 setup_mmd_tools.py")


def safe_op(op, **kwargs):
    """按当前 Blender 版本真实存在的参数过滤，避免版本差异直接 TypeError"""
    valid = set(op.get_rna_type().properties.keys())
    dropped = sorted(k for k in kwargs if k not in valid)
    if dropped:
        log("  当前版本不支持这些导出参数，已忽略:", dropped)
    return op(**{k: v for k, v in kwargs.items() if k in valid})


def clear_scene():
    """清空场景。不用 read_factory_settings()，那会把刚启用的 MMD Tools 一起重置掉"""
    if bpy.context.object and bpy.context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    bpy.ops.object.select_all(action='SELECT')
    bpy.ops.object.delete()
    for coll in (bpy.data.meshes, bpy.data.armatures, bpy.data.materials,
                 bpy.data.images, bpy.data.objects, bpy.data.actions):
        for item in list(coll):
            if item.users == 0:
                try:
                    coll.remove(item)
                except Exception:
                    pass
    # MMD 材质会留下节点组、被 fake user 钉住的贴图等，一并清掉，
    # 否则批量转换时内存会越滚越大（实测连续转 24 个模型会崩在最后一个上）
    try:
        bpy.data.orphans_purge(do_recursive=True)
    except Exception:
        pass


def scene_meshes():
    return [o for o in bpy.context.scene.objects if o.type == 'MESH']


def model_bounds():
    """返回 (包围盒尺寸, 最低点 z)，模型为空时返回 None"""
    from mathutils import Vector
    pts = []
    for o in scene_meshes():
        for corner in o.bound_box:
            pts.append(o.matrix_world @ Vector(corner))
    if not pts:
        return None
    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    zs = [p.z for p in pts]
    size = Vector((max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs)))
    return size, min(zs)


# --------------------------------------------------------------------------
# 材质简化：MMD 节点材质 -> Principled BSDF + 漫反射贴图
# --------------------------------------------------------------------------

def simplify_materials():
    """把 MMD 的节点组材质换成普通 Principled BSDF 材质。

    MMD 材质里那张漫反射贴图对 FBX 导出器来说藏在自定义节点组里，
    经常导不出来，结果 Unity 里模型是纯灰的。这里显式地把 image
    接到 Base Color，导出器就认得了。
    """
    converted = 0
    no_tex = []
    for mat in bpy.data.materials:
        if not mat.use_nodes or mat.node_tree is None:
            continue

        img = None
        for node in mat.node_tree.nodes:
            if node.type == 'TEX_IMAGE' and node.image is not None:
                img = node.image
                break

        if img is None:
            no_tex.append(mat.name)
            continue

        new = bpy.data.materials.new(name=mat.name + "_fbx")
        new.use_nodes = True
        nt = new.node_tree
        nt.nodes.clear()

        out = nt.nodes.new("ShaderNodeOutputMaterial")
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = img
        tex.location = (-400, 0)
        bsdf.location = (-100, 0)
        out.location = (200, 0)

        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
        nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
        nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

        # 4.2+ 用 surface_render_method，老版本用 blend_method
        if hasattr(new, "surface_render_method"):
            new.surface_render_method = 'BLENDED'
        elif hasattr(new, "blend_method"):
            new.blend_method = 'BLEND'

        # 逐个槽位替换（同一个材质可能被多个物体用）
        for obj in bpy.data.objects:
            if obj.type != 'MESH':
                continue
            for slot in obj.material_slots:
                if slot.material == mat:
                    slot.material = new

        mat.name = mat.name + "_mmd_orig"
        new.name = new.name.replace("_fbx", "")
        converted += 1

    log(f"  材质简化: {converted} 个带贴图的已转换"
        + (f"，{len(no_tex)} 个无贴图材质保持原样" if no_tex else ""))
    return converted


def _is_identity(m, eps=1e-6):
    return all(abs(m[i][j] - (1.0 if i == j else 0.0)) < eps
               for i in range(4) for j in range(4))


def apply_transforms():
    """把旋转缩放烘进网格数据，避免导出的 FBX 带着父级旋转。

    两个坑：
    - 网格数据被多个物体共享时（multi user），transform_apply 会直接报错中止，
      所以要先把共享断开。
    - 变换本来就是单位矩阵的物体根本不用动，跳过可以少一次全局算子调用。
    """
    from mathutils import Matrix
    todo = []
    for o in bpy.context.scene.objects:
        if o.type != 'MESH':
            continue
        if _is_identity(o.matrix_basis):
            continue
        if o.data.users > 1:
            o.data = o.data.copy()          # 断开共享，否则 apply 会 multi user 报错
        todo.append(o)

    if not todo:
        return

    bpy.ops.object.select_all(action='DESELECT')
    for o in todo:
        o.select_set(True)
    bpy.context.view_layer.objects.active = todo[0]
    try:
        bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
        log(f"  已应用旋转缩放: {len(todo)} 个物体")
    except Exception as e:
        log("  transform_apply 失败，改为逐个烘焙:", repr(e))
        for o in todo:
            o.data.transform(o.matrix_basis)
            o.matrix_basis = Matrix.Identity(4)


def textured_material_stats():
    """返回 (带贴图的材质数, 场景里用到的材质总数)，用来快速发现贴图丢失"""
    mats = set()
    for o in scene_meshes():
        for slot in o.material_slots:
            if slot.material is not None:
                mats.add(slot.material)
    with_tex = 0
    for m in mats:
        if m.node_tree is not None and any(
                n.type == 'TEX_IMAGE' and n.image is not None for n in m.node_tree.nodes):
            with_tex += 1
    return with_tex, len(mats)


# --------------------------------------------------------------------------
# 单个文件转换
# --------------------------------------------------------------------------

def import_pmx(pmx_path, scale, want_physics, verbose=False):
    op = bpy.ops.mmd_tools.import_model
    rna = op.get_rna_type()

    # types 是个枚举集合，各版本成员可能不同，取交集再传
    kwargs = {}
    types_prop = rna.properties.get("types")
    if types_prop is not None:
        available = {item.identifier for item in types_prop.enum_items}
        want = {"MESH", "ARMATURE", "MORPHS"}
        if want_physics:
            want.add("PHYSICS")
        picked = want & available
        if picked:
            kwargs["types"] = picked
            log("  导入类型:", sorted(picked), " (可选:", sorted(available), ")")

    # 不设置的话 mmd_tools 会把整份骨骼/morph/刚体清单按 INFO 级别打到 stderr，几百行
    if "log_level" in rna.properties:
        kwargs["log_level"] = 'INFO' if verbose else 'ERROR'

    safe_op(op,
            filepath=pmx_path,
            scale=scale,
            clean_model=False,      # 关键：清理会改顶点顺序，morph/材质分组会错位
            remove_doubles=False,   # 关键：同上，会破坏顶点索引
            **kwargs)
    log("  导入完成")


def export_fbx(fbx_path, embed, bake_anim=False):
    for o in bpy.context.scene.objects:
        o.select_set(True)
    if bpy.context.scene.objects:
        bpy.context.view_layer.objects.active = bpy.context.scene.objects[0]

    safe_op(bpy.ops.export_scene.fbx,
            filepath=fbx_path,
            use_selection=False,
            object_types={'MESH', 'ARMATURE', 'EMPTY'},
            apply_scale_options='FBX_SCALE_ALL',
            mesh_smooth_type='FACE',
            use_mesh_modifiers=True,
            add_leaf_bones=False,
            primary_bone_axis='Y',      # Unity 期望的主轴
            secondary_bone_axis='X',
            bake_anim=bake_anim,
            # 注意: embed_textures 只在 path_mode='COPY' 下生效，
            # 设成 AUTO/RELATIVE 会静默不嵌入（导出的 FBX 里根本没有贴图）
            path_mode='COPY',
            embed_textures=embed,
            axis_forward='-Z',
            axis_up='Y')


def convert(pmx_path, fbx_path, scale, embed, simple_mats, want_physics, verbose=False):
    t0 = time.time()
    log("=" * 60)
    log("转换:", os.path.basename(pmx_path))
    log("  输出:", fbx_path)

    clear_scene()
    import_pmx(pmx_path, scale, want_physics, verbose)

    bounds = model_bounds()
    if bounds is None:
        raise RuntimeError("导入后场景里没有任何网格，模型可能是空的或是纯物理物体")
    size, min_z = bounds
    log(f"  尺寸: 宽 {size.x:.3f}  深 {size.y:.3f}  高 {size.z:.3f} (米)  最低点 z={min_z:.3f}")

    obj_count = len(scene_meshes())
    arm = [o for o in bpy.context.scene.objects if o.type == 'ARMATURE']
    log(f"  网格物体 {obj_count} 个，骨骼 {len(arm)} 副"
        + (f"，骨骼数 {len(arm[0].data.bones)}" if arm else ""))
    verts = sum(len(o.data.vertices) for o in scene_meshes())
    tris = sum(len(o.data.polygons) for o in scene_meshes())
    vgroups = max((len(o.vertex_groups) for o in scene_meshes()), default=0)
    shapes = max((len(o.data.shape_keys.key_blocks)
                  for o in scene_meshes() if o.data.shape_keys), default=0)
    log(f"  顶点 {verts}，面 {tris}，顶点组 {vgroups}，形变键 {shapes}")

    if simple_mats:
        simplify_materials()

    tex_n, mat_n = textured_material_stats()
    log(f"  材质带贴图: {tex_n}/{mat_n}" + ("   ⚠️ 一张贴图都没有，检查贴图文件夹" if tex_n == 0 else ""))

    # 应用旋转缩放，免得导出的 FBX 带着 90 度父级旋转
    apply_transforms()

    os.makedirs(os.path.dirname(os.path.abspath(fbx_path)), exist_ok=True)
    export_fbx(fbx_path, embed)

    if not os.path.exists(fbx_path):
        raise RuntimeError("导出后没找到 FBX 文件，导出应该失败了")

    mb = os.path.getsize(fbx_path) / 1024 / 1024
    bone_count = len(arm[0].data.bones) if arm else 0
    log(f"  ✅ 完成: {mb:.2f} MB，用时 {time.time() - t0:.1f} 秒")
    # 机器可读结果行：全 ASCII，方便批处理脚本跨编码解析
    log(f"  RESULT|name={os.path.basename(pmx_path)}|verts={verts}|faces={tris}"
        f"|bones={bone_count}|vgroups={vgroups}|shapes={shapes}|tex={tex_n}/{mat_n}"
        f"|mb={mb:.2f}|sec={time.time() - t0:.1f}")
    return True


# --------------------------------------------------------------------------
# 入口
# --------------------------------------------------------------------------

def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []

    flags = {a for a in argv if a.startswith("--")}
    positional = [a for a in argv if not a.startswith("--")]

    scale = 0.08
    for a in flags:
        if a.startswith("--scale="):
            scale = float(a.split("=", 1)[1])

    embed = "--embed" in flags
    simple_mats = "--keep-materials" not in flags
    want_physics = "--physics" in flags
    verbose = "--verbose" in flags
    recursive = "--recursive" in flags

    if len(positional) < 2:
        log("用法: blender --background --python pmx2fbx.py -- <源.pmx|源目录> <输出.fbx|输出目录>")
        log("     目录模式加 --recursive 会连子目录一起扫，并在输出侧镜像同样的目录结构")
        sys.exit(1)

    src, dst = positional[0], positional[1]
    log("MMD Tools 模块:", ensure_mmd_tools())

    done, failed = 0, []
    if os.path.isdir(src):
        if recursive:
            files = []
            for root, _dirs, names in os.walk(src):
                for n in names:
                    if n.lower().endswith((".pmx", ".pmd")):
                        files.append(os.path.join(root, n))
            files.sort()
        else:
            files = sorted(glob.glob(os.path.join(src, "*.pmx"))
                           + glob.glob(os.path.join(src, "*.pmd")))

        if not files:
            log("目录里没找到 .pmx/.pmd:", src)
            sys.exit(1)

        log(f"共 {len(files)} 个模型待转换" + ("（递归扫描子目录）" if recursive else "（只扫当前层）"))
        for i, f in enumerate(files, 1):
            # 镜像源目录结构：src/角色/模型.pmx -> dst/角色/模型.fbx
            rel = os.path.relpath(f, src)
            out = os.path.join(dst, os.path.splitext(rel)[0] + ".fbx")
            log(f"[{i}/{len(files)}]")
            try:
                convert(f, out, scale, embed, simple_mats, want_physics, verbose)
                done += 1
            except Exception as e:
                log("  ❌ 失败:", repr(e))
                failed.append((f, repr(e)))
    else:
        try:
            convert(src, dst, scale, embed, simple_mats, want_physics, verbose)
            done += 1
        except Exception as e:
            import traceback
            traceback.print_exc()
            failed.append((src, repr(e)))

    log("=" * 60)
    log(f"结束: 成功 {done}，失败 {len(failed)}")
    for f, err in failed:
        log("  失败:", f, err)


main()
