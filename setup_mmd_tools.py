# setup_mmd_tools.py —— 一次性安装 MMD Tools 扩展
# 用法: blender --background --python setup_mmd_tools.py -- [可选: 本地扩展zip路径]
import sys
import bpy

CANDIDATES = ("mmd_tools", "bl_ext.blender_org.mmd_tools", "bl_ext.user_default.mmd_tools")


def log(*a):
    print("[setup]", *a)
    sys.stdout.flush()


def find_enabled():
    for n in CANDIDATES:
        if n in bpy.context.preferences.addons:
            return n
    return None


log("Blender", bpy.app.version_string)
log("配置目录:", bpy.utils.user_resource('CONFIG'))

# 默认是关的，不打开则 package_install 直接 poll 失败
sysprefs = bpy.context.preferences.system
if hasattr(sysprefs, "use_online_access"):
    sysprefs.use_online_access = True
    log("已开启 online access:", sysprefs.use_online_access)
else:
    log("注意: system 偏好里没有 use_online_access")

already = find_enabled()
if already:
    log("已经处于启用状态:", already)
else:
    repos = bpy.context.preferences.extensions.repos
    online_idx = None
    for i, r in enumerate(repos):
        url = getattr(r, "remote_url", "") or ""
        log(f"repo[{i}] module={r.module} name={r.name} enabled={r.enabled} url={url}")
        if "extensions.blender.org" in url:
            online_idx = i

    ok = False
    if online_idx is not None:
        try:
            bpy.ops.extensions.repo_sync(repo_index=online_idx)
            log("仓库同步完成")
        except Exception as e:
            log("仓库同步失败(不致命):", repr(e))
        try:
            r = bpy.ops.extensions.package_install(
                repo_index=online_idx, pkg_id="mmd_tools", enable_on_install=True)
            log("在线安装返回:", r)
            ok = True
        except Exception as e:
            log("在线安装失败:", repr(e))

    if not ok:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
        if argv and argv[0]:
            try:
                r = bpy.ops.extensions.package_install_files(
                    filepath=argv[0], repo_index=online_idx or 0, enable_on_install=True)
                log("本地 zip 安装返回:", r)
                ok = True
            except Exception as e:
                log("本地 zip 安装失败:", repr(e))
        else:
            log("没有提供本地 zip 回退路径")

log("最终启用状态:", find_enabled())

# 验证导入算子存在，并打印它接受的参数
try:
    rna = bpy.ops.mmd_tools.import_model.get_rna_type()
    log("mmd_tools.import_model 可用")
    log("参数:", sorted(rna.properties.keys()))
except Exception as e:
    log("mmd_tools.import_model 不可用:", repr(e))

try:
    log("export_scene.fbx 可用:", bool(bpy.ops.export_scene.fbx.get_rna_type()))
except Exception as e:
    log("export_scene.fbx 不可用:", repr(e))
