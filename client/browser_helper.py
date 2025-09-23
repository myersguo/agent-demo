import asyncio
import os
import sys
from browser_use import Agent
from browser_use.browser import BrowserSession 
from browser_use import llm  

from dotenv import load_dotenv

# Load environment variables from the root .env file
dotenv_path = os.path.join(os.path.dirname(__file__), '..', '.env')
load_dotenv(dotenv_path=dotenv_path)

# --- LLM Configuration ---
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL")
MODEL_NAME = os.getenv("MODEL_NAME") or "gpt-3.5-turbo"

class BrowserHelper:
    def __init__(self, headless: bool = True):
        """
        初始化 BrowserUse 助手
        :param headless: 是否启用无头模式
        """
        if not OPENAI_API_KEY:
            raise ValueError("请设置 OPENAI_API_KEY 环境变量")

        self.headless = headless
        self.browser = BrowserSession(headless=self.headless) 

        # 配置 LLM
        self.llm = llm.ChatOpenAI(
                model=MODEL_NAME,
                api_key=OPENAI_API_KEY,
                base_url=OPENAI_BASE_URL,
                add_schema_to_system_prompt=True
            )

    async def run_task(self, task_prompt: str):
        """
        使用 LLM + 浏览器执行一个任务
        :param task_prompt: 任务描述（自然语言）
        """
        agent = Agent(task=task_prompt, 
                      llm=self.llm, 
                      browser=self.browser,  
                      use_vision=True
                      )
        result = await agent.run()
        return result




if __name__ == "__main__":
    async def main():
        if len(sys.argv) < 2:
            print("Usage: python browser_helper.py <objective>")
            return
        task = sys.argv[1]

        helper = BrowserHelper(headless=False)
        result = await helper.run_task(task)
        print("执行结果:", result)

    asyncio.run(main())
