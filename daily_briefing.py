"""
每日智能简讯推送脚本（Gemini 版）
功能：调用 Google Gemini API（含 Google Search 联网搜索）生成每日简讯，推送至企业微信群机器人
模型：gemini-2.0-flash（免费额度充足，联网搜索能力强）
"""

import os
import time
import requests
from datetime import datetime, timedelta
import pytz


# ─────────────────────────────────────────────
# 配置区（敏感信息请放入环境变量，不要硬编码）
# ─────────────────────────────────────────────
GEMINI_API_KEY     = os.environ.get("GEMINI_API_KEY", "")
WEIXIN_WEBHOOK_URL = os.environ.get("WEIXIN_WEBHOOK_URL", "")

# 推荐模型：gemini-2.0-flash（速度快、免费额度多、支持 Google Search）
# 备选模型：gemini-2.5-pro（推理更强，但消耗更多配额）
GEMINI_MODEL       = "gemini-2.0-flash"
PUSH_TIME_ZONE     = "Asia/Shanghai"

GEMINI_API_URL = (
    f"https://generativelanguage.googleapis.com/v1beta/models/"
    f"{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
)


# ─────────────────────────────────────────────
# 核心提示词
# ─────────────────────────────────────────────
def build_prompt(date_str: str) -> str:
    return f"""你是一名专业资深的行业及形势分析师，今天是 {date_str}，请使用 Google Search 联网搜索，综合国内外各大网站、新闻平台、咨询平台、数据平台，全面准确地分析以下内容，生成今日每日简讯：

---

## 一、🤖 AI 行业动向（昨日）
请搜索并整理昨日 AI 行业的重要动态，包括：
- 新发布的 AI 模型、产品、工具
- 重要的 AI 公司融资/并购/战略事件
- 有影响力的 AI 研究成果或政策

以表格展示，列：| 事件 | 简要描述 | 影响 | 来源链接 |

---

## 二、🌍 国内外重要大事（昨日）
请搜索并整理昨日全球重要新闻，包括：
- 政策变化（中美欧等主要经济体）
- 危机/冲突/外交事件
- 重要金融货币政策举措

以表格展示，列：| 地区 | 事件 | 影响分析 | 来源链接 |

---

## 三、📈 金融市场行情（昨日收盘）
请搜索整理以下数据，以表格展示，列：| 品种 | 最新价/指数 | 涨跌 | 涨跌幅 |

子表一：黄金
- 国际金价（COMEX/现货 XAU/USD）
- 国内金价（沪金主力合约 AU）

子表二：美股
- 道琼斯工业指数（DJIA）
- 纳斯达克综合指数（NASDAQ）
- 标普500指数（SPX）
- 英伟达（NVDA）、苹果（AAPL）、微软（MSFT）、特斯拉（TSLA）、谷歌（GOOGL）

子表三：A股
- 上证指数、深证成指、创业板指
- 宁德时代、贵州茅台、比亚迪、中芯国际、阿里巴巴（港股）

---

## 四、🔮 趋势分析与展望
基于以上信息，请对以下维度给出 2-3 句精准判断：
1. 全球经济/地缘风险趋势
2. AI 行业近期走向
3. A股/港股短期关注点

---

**注意事项：**
- 数据必须准确，如无法确认则标注"数据待核实"
- 每条新闻/数据尽可能附原文链接
- 语言简洁专业，表格整齐，适合在企业微信中阅读
- 总字数控制在 2000 字以内
"""


# ─────────────────────────────────────────────
# 调用 Gemini API（含 Google Search 联网搜索）
# ─────────────────────────────────────────────
def call_gemini_with_search(prompt: str) -> str:
    payload = {
        "contents": [
            {
                "parts": [{"text": prompt}],
                "role": "user"
            }
        ],
        # ✅ 开启 Google Search 联网搜索（Gemini 原生支持，无需额外付费）
        "tools": [
            {"google_search": {}}
        ],
        "generationConfig": {
            "temperature": 0.3,      # 降低随机性，确保数据准确
            "maxOutputTokens": 4096,
            "responseMimeType": "text/plain"
        }
    }

    print("📡 正在调用 Gemini API（含 Google Search 联网搜索）...")
    response = requests.post(
        GEMINI_API_URL,
        headers={"Content-Type": "application/json"},
        json=payload,
        timeout=120
    )

    if response.status_code != 200:
        raise Exception(f"Gemini API 错误 {response.status_code}: {response.text}")

    data = response.json()

    # 提取文本内容
    try:
        candidates = data.get("candidates", [])
        if not candidates:
            raise Exception("Gemini 返回空结果")

        parts = candidates[0].get("content", {}).get("parts", [])
        full_text = "".join(p.get("text", "") for p in parts)

        if not full_text.strip():
            # 检查是否被安全过滤
            finish_reason = candidates[0].get("finishReason", "UNKNOWN")
            raise Exception(f"Gemini 返回空文本，结束原因: {finish_reason}")

        return full_text.strip()

    except (KeyError, IndexError) as e:
        raise Exception(f"解析 Gemini 响应失败: {e}\n原始响应: {data}")


# ─────────────────────────────────────────────
# 企业微信机器人推送（支持长文本自动分段）
# ─────────────────────────────────────────────
def send_to_weixin(content: str, date_str: str):
    if not WEIXIN_WEBHOOK_URL:
        print("⚠️  未配置企业微信 Webhook，跳过推送，内容已打印到控制台：")
        print(content)
        return

    # 企业微信单条消息限制 4096 字符，超长则分段发送
    header = f"📰 **每日智能简讯 · {date_str}**\n{'─' * 30}\n\n"
    full_message = header + content

    max_len = 4000
    chunks = []

    if len(full_message) <= max_len:
        chunks = [full_message]
    else:
        paragraphs = full_message.split("\n\n")
        current_chunk = ""
        part = 1
        for para in paragraphs:
            if len(current_chunk) + len(para) + 2 > max_len:
                chunks.append(current_chunk)
                current_chunk = f"（续 第{part + 1}段）\n\n" + para + "\n\n"
                part += 1
            else:
                current_chunk += para + "\n\n"
        if current_chunk.strip():
            chunks.append(current_chunk)

    total = len(chunks)
    for i, chunk in enumerate(chunks, 1):
        payload = {
            "msgtype": "markdown",
            "markdown": {
                "content": chunk if total == 1 else f"[{i}/{total}]\n\n{chunk}"
            }
        }
        resp = requests.post(WEIXIN_WEBHOOK_URL, json=payload, timeout=10)
        result = resp.json()
        if result.get("errcode") == 0:
            print(f"✅ 第 {i}/{total} 段发送成功")
        else:
            print(f"❌ 第 {i}/{total} 段发送失败: {result}")

        if i < total:
            time.sleep(1)  # 避免发送过快被限流


# ─────────────────────────────────────────────
# 主流程
# ─────────────────────────────────────────────
def main():
    tz = pytz.timezone(PUSH_TIME_ZONE)
    now = datetime.now(tz)
    yesterday = (now - timedelta(days=1)).strftime("%Y年%m月%d日")
    today_str = now.strftime("%Y-%m-%d")

    print(f"🕗 执行时间（北京）: {now.strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"📅 简讯日期: {yesterday}")
    print(f"🤖 使用模型: {GEMINI_MODEL}")

    # 1. 生成简讯内容
    prompt = build_prompt(yesterday)
    briefing = call_gemini_with_search(prompt)

    print("\n" + "=" * 50)
    print("📄 生成的简讯内容预览（前500字）：")
    print(briefing[:500])
    print("=" * 50 + "\n")

    # 2. 推送至企业微信
    send_to_weixin(briefing, today_str)
    print("🎉 每日简讯推送完成！")


if __name__ == "__main__":
    main()
