# ai-pack（可选：本地 AI 增强包）

核心程序**不需要**这个文件夹也能完成全部核心功能（文档解析、审校、刷题、模拟考试、OCR）。

如果你想在没有网络的情况下使用 **AI 识别文档**，可以把本地推理运行时和模型放到这个文件夹：

```
ai-pack/
├─ llama-server.exe        llama.cpp 的 Windows 构建（建议 CUDA 12.8+，支持 RTX 50 系）
├─ *.dll                   llama-server 随附的运行库（保持在同一目录）
└─ models/
   └─ qwen3-8b-q4_k_m.gguf Qwen3-8B 等 8B 级中文模型的 4-bit GGUF（约 5GB）
```

- 已装好示例：`llama-server.exe`（llama.cpp b13810，CUDA 13.5 版）+ `models/Qwen3-8B-Q4_K_M.gguf`（约 5GB）。
  程序启动它时默认地址为 `http://127.0.0.1:18080/v1`（未占用 8080 是为了避免与 Steam 等程序冲突）。
- 也可以把可执行文件和 `.gguf` 放在其他位置，然后在程序的「设置 → 本地 AI」里填写路径。
- 不放置此文件夹也可以使用已启动的本地服务（例如 Ollama：`ollama serve`，接口 `http://127.0.0.1:11434/v1`），
  或在「设置」中改用在线 API（会把文档文字发送给你填写的服务商）。
- 建议配置：8GB 显存以上的独显；8B 4-bit 模型约占用 6GB 显存。显存不足时请使用规则解析或在线 API。
- 程序只在点击「AI 识别文档…」且「设置」中默认使用「本地 AI」时，才会自动启动 `llama-server`。
