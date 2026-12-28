# -*- coding: utf-8 -*-
"""diag_nodes.py —— 打印 MMD Tools 材质节点树里每个节点的名字/类型/贴图"""
import sys
import bpy

argv = sys.argv[sys.argv.index("--") + 1:]
pmx = argv[0]
want = argv[1:] if len(argv) > 1 else []


def log(*a):
    print("[nodes]", *a)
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

for mat in bpy.data.materials:
    if want and mat.name not in want:
        continue
    if not mat.node_tree:
        continue
    log("=" * 70)
    log(f"材质: {mat.name}   节点数 {len(mat.node_tree.nodes)}")
    for i, node in enumerate(mat.node_tree.nodes):
        img = ""
        if node.type == 'TEX_IMAGE' and node.image:
            img = f"  image={node.image.name}  size={tuple(node.image.size)}"
        inputs = ""
        if node.type == 'BSDF_PRINCIPLED':
            try:
                inputs = ("  BaseColor<= " +
                          ",".join(l.from_node.name for l in node.inputs['Base Color'].links))
            except Exception:
                pass
        log(f"  [{i:>2}] type={node.type:<18} name={node.name!r:<28}{img}{inputs}")

    # 顺着 Surface 反推：哪个 Image Texture 最终喂给了输出
    log("  --- 从材质输出反查链路上的贴图 ---")
    out = next((n for n in mat.node_tree.nodes if n.type == 'OUTPUT_MATERIAL'), None)
    if out and out.inputs['Surface'].links:
        cur = out.inputs['Surface'].links[0].from_node
        seen = set()
        stack = [cur]
        while stack:
            n = stack.pop()
            if n.name in seen:
                continue
            seen.add(n.name)
            if n.type == 'TEX_IMAGE':
                log(f"      {n.name} -> image={n.image.name if n.image else None}")
            for inp in n.inputs:
                for l in inp.links:
                    stack.append(l.from_node)
