# Agent Demo

这是一个基于大语言模型（LLM）的 Agent Demo 项目，它结合了 Flask 后端和 Python 客户端，能够理解用户指令并执行多种任务，包括与本地文件系统交互和进行网络浏览。

## 功能

- **对话模式**: 直接与用户进行对话。
- **任务执行**:
  - `execute_shell`: 执行 Shell 命令。
  - `read_file`: 读取文件内容。
  - `write_file`: 写入文件内容。
  - `browser_use`: 使用浏览器进行网页浏览和信息提取。

## 技术栈

- **后端**: Flask, Flask-SocketIO, OpenAI
- **前端**: HTML, CSS, JavaScript, Socket.IO
- **客户端**: Python, Socket.IO, Playwright

## 项目结构

```
/
├── .env                # 环境变量
├── client/             # Agent 客户端
│   ├── browser_helper.py # 浏览器操作的辅助脚本
│   ├── client.py       # 客户端主程序
│   └── requirements.txt# 客户端依赖
├── server/             # Web 服务器
│   ├── app.py          # Flask 应用
│   ├── requirements.txt# 服务器依赖
│   └── templates/
│       └── index.html  # 前端页面
└── workspace/          # Agent 的工作目录
```

## 安装

1.  **克隆项目**
    ```bash
    git clone https://github.com/your-username/agent-demo.git
    cd agent-demo
    ```

2.  **设置环境变量**
    在项目根目录下创建一个 `.env` 文件，并参考 `.env.example` 文件配置以下变量：
    ```
    OPENAI_API_KEY="your-openai-api-key"
    OPENAI_BASE_URL="your-openai-base-url" # 可选
    MODEL_NAME="your-model-name"
    ```

3.  **安装依赖**
    - **服务器**:
      ```bash
      pip install -r server/requirements.txt
      ```
    - **客户端**:
      ```bash
      pip install -r client/requirements.txt
      playwright install # 安装浏览器驱动
      ```

## 运行

1.  **启动服务器**:
    ```bash
    python server/app.py
    ```
    服务器将运行在 `http://localhost:5000`。

2.  **启动客户端**:
    ```bash
    python client/client.py
    ```

3.  **访问应用**:
    在浏览器中打开 `http://localhost:5000`，你将看到一个聊天界面。现在，你可以向 Agent 发出指令了。

## 使用示例

- **查询天气**: "今天北京天气怎么样？"
- **文件操作**: "在 `workspace` 目录下创建一个名为 `hello.txt` 的文件，内容是 'Hello, Agent!'。"
- **网页浏览**: "访问 https://www.bing.com 并搜索‘大语言模型’。"
