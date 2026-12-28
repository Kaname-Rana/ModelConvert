# -*- coding: utf-8 -*-
# probe_mmd.py —— 列出 MMD Tools 提供的算子和参数，写入说明书前用来核对
import sys
import bpy

log = lambda *a: (print("[probe]", *a), sys.stdout.flush())

if "bl_ext.blender_org.mmd_tools" not in bpy.context.preferences.addons:
    for m in ("bl_ext.blender_org.mmd_tools", "mmd_tools"):
        try:
            bpy.ops.preferences.addon_enable(module=m)
        except Exception:
            pass

log("=== MMD Tools 提供的算子 ===")
names = sorted(n for n in dir(bpy.ops.mmd_tools) if not n.startswith("_"))
for n in names:
    log("  mmd_tools." + n)

for op_name in ("import_vmd", "import_model", "export_vmd"):
    log(f"=== mmd_tools.{op_name} 参数 ===")
    try:
        rna = getattr(bpy.ops.mmd_tools, op_name).get_rna_type()
        for k, p in sorted(rna.properties.items()):
            if k in ("rna_type",):
                continue
            default = getattr(p, "default", None)
            log(f"  {k:28s} type={p.type:12s} default={default}")
    except Exception as e:
        log("  不可用:", repr(e))
