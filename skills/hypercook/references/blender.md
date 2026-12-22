# 在 Blender 里做

先看版本，脚本接口随版本变化：

```bash
blender --version
```

无界面运行脚本，以及渲染第 1 帧：

```bash
blender -b scene.blend --python build.py
blender -b scene.blend -o //render_#### -F PNG -f 1
```

参数按顺序执行，所以 `-o` 和 `-F` 要放在 `-f` 前面。

- 渲染引擎的内部名字换过。不要写死 Eevee 的名字，用 `scene.render.bl_rna.properties["engine"].enum_items` 查当前可用值；Cycles 是插件提供的，名字是 `CYCLES`。
- 脚本里优先用 `bpy.data` 建对象和改属性。`bpy.ops` 依赖当前窗口和选中状态，无界面运行时容易失败。
- 试看用低采样、半分辨率，定稿再拉满。
- 结束时显式保存：`bpy.ops.wm.save_as_mainfile(filepath=...)`，另存为新文件，不覆盖用户的原件。
- 运行后打开渲染图看一眼。脚本没报错不等于画面对。
