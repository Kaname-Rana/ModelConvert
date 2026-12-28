# PMX → FBX 转换工具

在 Blender 里跑的无头批处理转换器：**PMX/PMD → FBX**，保留网格、骨架、蒙皮权重、形变键（morph）和贴图材质。

## 本机环境（已配置好）

| 项目 | 值 |
|---|---|
| Blender | 5.2.2 LTS，Steam 安装：`C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe` |
| MMD Tools | 4.5.14，已作为扩展安装（模块名 `bl_ext.blender_org.mmd_tools`） |
| Blender 配置目录 | `%APPDATA%\Blender Foundation\Blender\5.2\config` |

换机器时，MMD Tools 要重新装一次（见下）。

## 1. 一次性安装 MMD Tools

```powershell
& "C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe" --background `
  --python setup_mmd_tools.py
```

它会打开 Blender 的 online access 开关，然后从 `extensions.blender.org` 装 MMD Tools。
如果在线装失败，可以先从 GitHub 下 zip，再作为参数传进去当回退：

```powershell
blender --background --python setup_mmd_tools.py -- "D:\path\mmd_tools.zip"
```

## 2. 转换

```powershell
# 单个文件
blender --background --python pmx2fbx.py -- "D:\模型\角色.pmx" "D:\输出\角色.fbx"

# 整个目录（只扫一层）
blender --background --python pmx2fbx.py -- "D:\模型" "D:\输出"

# 整个目录 + 子目录（输出侧镜像同样的目录结构）
blender --background --python pmx2fbx.py -- "D:\模型" "D:\输出" --recursive
```

### 大批量（20 个以上）请用 convert_folder.ps1

```powershell
powershell -ExecutionPolicy Bypass -File .\convert_folder.ps1 "D:\模型" "D:\输出"
```

**为什么**：一次 Blender 会话里连续导入几十个模型，内存会越滚越大（贴图解码后尤其吃内存），
实测连续转 24 个模型时会在最后一个上以 `EXCEPTION_ACCESS_VIOLATION (0xC0000005)` 崩溃。
`convert_folder.ps1` 每个模型单起一个进程，内存完全隔离，崩一个不影响其他，还支持断点续跑：

```powershell
.\convert_folder.ps1 "D:\模型" "D:\输出" -SkipExisting    # 已转过的跳过
.\convert_folder.ps1 "D:\模型" "D:\输出" -Embed           # 贴图嵌进 FBX
```

可选开关：

| 开关 | 作用 |
|---|---|
| `--scale=0.08` | MMD 单位换算，默认 0.08。MMD 角色约 20~26 单位高，乘 0.08 得到 1.6~2.1 米 |
| `--embed` | 贴图嵌进 FBX 变成单文件；默认是复制到同目录的 `.fbm` 文件夹 |
| `--keep-materials` | 保留 MMD 原始节点材质；**默认会换成 Principled BSDF**，否则贴图导不进 FBX。⚠️ 实测加了这个开关后 FBX 里 0/11 个材质带贴图，**进 Unity 会是纯灰的**，只给"要在 Blender 里继续调材质"的场景用 |
| `--physics` | 连物理刚体一起导入（FBX 里存不下，一般不用） |
| `--verbose` | 打印 mmd_tools 的完整 INFO 日志（默认只报错，否则会刷几百行） |

## 3. 验证

把导出的 FBX 重新导入空场景，统计网格/骨骼/形变键/材质，并渲染三视图预览：

```powershell
blender --background --python verify_fbx.py -- "D:\输出\角色.fbx" "D:\输出"
```

会在输出目录生成 `角色_preview_front.png` / `_back.png` / `_three_quarter.png`。
只想看数据报告、不要渲染（快很多，5 秒 vs 90 秒）就加 `--no-render`。

批量验收一整个输出目录（一次会话逐个回读，最后出汇总表，自动标出无骨骼/无贴图/尺寸异常的模型）：

```powershell
blender --background --python verify_batch.py -- "D:\输出\原神_FBX"            # 只出数据表
blender --background --python verify_batch.py -- "D:\输出\原神_FBX" --render   # 每个再渲染一张预览图
```

实测输出：

```
模型                  顶点     面   骨骼  顶点组  形变键  材质(带图)  高(m)    MB  状态
派蒙\派蒙.fbx         10379  13798  219   124    52     8/8     0.824  1.50  ✅
迪卢克\迪卢克.fbx      36031  51190  411   274    46    11/11    1.652  3.48  ✅
合计 24 个：正常 24，有问题 0
```

`--render` 出的预览图可以拼成一张总览图：

```powershell
python make_contact_sheet.py "D:\输出\原神_FBX" "D:\输出\原神_FBX\_总览.png" 6
```

完整的参数说明、Unity 导入指南、故障排查见 **[使用说明书.md](使用说明书.md)**。

## 实测结果：涂山小玉桃兔绮乐皮肤v1.3

| 指标 | 源 PMX | 导出并回读的 FBX |
|---|---|---|
| 顶点 | 67,176 | 67,176 ✅ |
| 三角面 | 98,116 | 98,116 ✅ |
| 骨骼 | 441（PMX 记录） | 485（含 IK/显示用骨骼） ✅ |
| 形变键 morph | 77 | 77 ✅ |
| 材质 | 9 | 9/11 带贴图 ✅ |
| 贴图 | 8 | 8 张复制进 `.fbm` ✅ |
| 尺寸 | — | 宽 1.279 × 深 0.697 × 高 2.059 米 |
| 文件 | 8.53 MB | 9.53 MB（+ 贴图 9.3 MB） |
| 耗时 | — | 约 5 秒 |

## 转换后一定会丢的东西

- **物理刚体/关节**：278 个刚体、269 个关节全部丢弃（FBX 没有这个概念）。Unity 里要用 DynamicBone / Magica Cloth 重做头发和裙摆。
- **卡通描边（Edge）**：MMD 的描边是渲染层效果，转格式必丢。
- **球面贴图（.spa/.sph）与 Toon 贴图**：标准 PBR 没有对应槽位。
- **后处理**：模型会显得比 MMD 里"发白"，因为只剩漫反射贴图。Unity 里套个 toon shader 就回来了。

## 在 Unity 里导入

1. 把 `.fbx` 和它的 `.fbm` 文件夹**放在一起**（贴图靠相对路径找）。
2. Model 导入页：`Scale Factor = 1`（尺寸已经在 Blender 里换算好了），`Convert Units` 不用勾。
3. Rig 页：`Animation Type` 选 **Humanoid** 或 Generic。想用 Humanoid 需要先做骨骼映射，注意这个模型的骨骼名是日文/英文混合的。
4. Materials 页：`Material Creation Mode` 选 `Standard`，Unity 会自动用 `.fbm` 里的贴图建材质。
5. 形变键会作为 **Blend Shapes** 出现，77 个表情可以直接用 `SkinnedMeshRenderer.SetBlendShapeWeight` 驱动。

## 版权提醒

该模型自带的 readme 写明：**禁止商用、仅限视频平台投稿、禁止公开用于非 MMD 活动**，版权属蛮啾网络。转换格式本身已经属于"改造"，对外发布前请对照原模型的使用条款。
