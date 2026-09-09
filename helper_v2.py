import time, json, os, sys
import argparse
import logging
import re
from playwright.sync_api import sync_playwright

try:
    from openai import OpenAI
except ImportError:
    OpenAI = None

URL = "https://aqxx.nju.edu.cn/"
WRONG_URL = "https://aqxx.nju.edu.cn/api/jeecg-boot/jcedutec/exam/unCorrect?_t={t}&id={exam_id}&type={tp}"

parser = argparse.ArgumentParser()
parser.add_argument("--mode", type=int, default=2, help="2: 模拟考试模式, 1: 正式考试模式")
parser.add_argument("--bank", type=str, default="bank.json", help="题库文件路径")
parser.add_argument("--runs", type=int, default=1, help="重复运行次数（仅模拟考试模式有效）")
parser.add_argument("--debug", action="store_true", help="开启调试模式")
parser.add_argument("--llm", action="store_true", help="题库未命中时使用 OpenAI 选择答案")
parser.add_argument("--llm-config", help="LLM 配置 JSON 文件路径（支持 baseURL、apiKey、model）")
parser.add_argument("--openai-model", help="OpenAI 模型名称")
parser.add_argument("--openai-api-key", help="OpenAI API Key（也可使用 OPENAI_API_KEY 环境变量）")
parser.add_argument("--openai-base-url", help="可选的 OpenAI API Base URL")
parser.add_argument("--llm-timeout", type=float, default=30, help="单次模型请求超时秒数，默认 30")
parser.add_argument("--llm-retries", type=int, default=1, help="模型请求失败后的重试次数，默认 1")
parser.add_argument("--log-file", default="helper_v2.log", help="日志文件路径，默认 helper_v2.log")
args = parser.parse_args()

logging.basicConfig(
    level=logging.DEBUG if args.debug else logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[logging.FileHandler(args.log_file, encoding="utf-8"), logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger(__name__)

exam_id = None
unknown_questions = {}
DEBUG = args.debug


def load_llm_settings():
    """读取本机 LLM 配置；命令行参数优先于配置，配置优先于环境变量。"""
    settings = {}
    config_path = args.llm_config or os.getenv("LLM_CONFIG")
    if config_path:
        try:
            with open(config_path, "r", encoding="utf-8") as file:
                settings = json.load(file)
            if not isinstance(settings, dict):
                raise ValueError("配置根节点必须是 JSON 对象")
        except Exception as exc:
            print(f"⚠️ 无法读取 LLM 配置文件 {config_path}: {exc}")
            logger.exception("无法读取 LLM 配置文件: %s", config_path)
            settings = {}

    return {
        "api_key": args.openai_api_key or settings.get("apiKey") or os.getenv("OPENAI_API_KEY"),
        "base_url": args.openai_base_url or settings.get("baseURL") or os.getenv("OPENAI_BASE_URL"),
        "model": args.openai_model or settings.get("model") or "gpt-5.6-terra",
    }


llm_settings = load_llm_settings()


def build_llm_client():
    """只在用户显式启用 --llm 时初始化，避免无意调用外部模型。"""
    if not args.llm:
        logger.info("LLM 兜底未启用")
        return None
    if not llm_settings["api_key"]:
        print("⚠️ 未找到 OPENAI_API_KEY，题库未命中时将回退选择 A")
        logger.warning("LLM 已启用但未提供 API Key；不会发起模型请求")
        return None
    if OpenAI is None:
        print("⚠️ 未安装 openai 包，请先执行: python -m pip install openai")
        logger.error("未安装 openai Python 包")
        return None
    kwargs = {
        "api_key": llm_settings["api_key"],
        "timeout": args.llm_timeout,
        "max_retries": args.llm_retries,
    }
    if llm_settings["base_url"]:
        kwargs["base_url"] = llm_settings["base_url"]
    logger.info(
        "初始化 LLM 客户端: model=%s, base_url=%s, timeout=%.1fs, retries=%d",
        llm_settings["model"], llm_settings["base_url"] or "OpenAI 默认地址",
        args.llm_timeout, args.llm_retries,
    )
    return OpenAI(**kwargs)


llm_client = build_llm_client()

def debug(func):
    def wrapper(*args, **kwargs):
        try:
            ret = func(*args, **kwargs)
            if DEBUG:
                print(f"Debug: {func.__name__} returned {ret}")
            return ret
        except Exception as e:
            print(f"Error in {func.__name__}: {e}")
            raise
    return wrapper

@debug
def solve_ques(ques, opts, my_bank):
    global unknown_questions
    correct_texts = my_bank.get(ques["text"])
    chosen = []
    if correct_texts:
        for key, text in opts.items():
            if text and text.strip() in [t.strip() for t in correct_texts]:
                chosen.append(key[-1].upper())
        if chosen:
            logger.info(
                "题库命中: type=%s, answer=%s, question=%r",
                ques["type"], ",".join(chosen), ques["text"][:120],
            )
        else:
            logger.warning(
                "题库命中但当前选项未匹配，改用 LLM 兜底: question=%r",
                ques["text"][:120],
            )
    
    if not chosen:
        llm_chosen = solve_with_llm(ques, opts)
        chosen = llm_chosen or ['A']
        # 仅缓存模型确实给出的答案。提交后，答对的会写入题库；答错的会被错题接口的正确答案覆盖。
        if llm_chosen:
            unknown_questions[ques["text"]] = [opts[c] for c in llm_chosen if c in opts]
            logger.info("暂存模型答案，等待考试结果确认后写入题库: %r", ques["text"][:80])
    return chosen


@debug
def solve_with_llm(ques, opts):
    """请求模型返回选项字母；无效响应或 API 错误时返回空列表。"""
    if llm_client is None:
        logger.info("跳过 LLM：客户端不可用；题目摘要=%r", ques["text"][:80])
        return []

    option_text = "\n".join(f"{key}. {value}" for key, value in opts.items())
    prompt = f"""你正在回答一题实验室安全知识题。请根据题干和选项判断正确答案。
题型：{ques['type']}
题干：{ques['text']}
选项：
{option_text}

只输出答案字母：单选题或判断题输出一个字母；多选题输出以英文逗号分隔的字母，例如 A,C,D。不要输出解释或其他文字。"""
    try:
        started_at = time.monotonic()
        logger.info(
            "开始 LLM 请求: model=%s, type=%s, options=%s, question=%r",
            llm_settings["model"], ques["type"], list(opts.keys()), ques["text"][:120],
        )
        response = llm_client.responses.create(
            model=llm_settings["model"],
            input=prompt,
            store=False,
        )
        answer = response.output_text.upper()
        logger.info(
            "LLM 请求完成: elapsed=%.2fs, response_id=%s, raw_answer=%r",
            time.monotonic() - started_at, getattr(response, "id", "unknown"), answer[:100],
        )
        valid_letters = set(opts.keys())
        # 只接受独立的选项字母，避免把 "Answer" 等解释文字误当作答案。
        letters = re.findall(r"(?<![A-Z])[A-Z](?![A-Z])", answer)
        selected = []
        for letter in letters:
            if letter in valid_letters and letter not in selected:
                selected.append(letter)

        if ques["type"] in ("单选题", "判断题"):
            selected = selected[:1]
        if selected:
            print(f"🤖 题库未命中，模型选择: {','.join(selected)}")
            logger.info("LLM 解析答案成功: %s", selected)
            return selected
        print(f"⚠️ 模型返回无效答案: {answer!r}")
        logger.warning("LLM 返回中未解析出有效选项")
    except Exception as exc:
        print(f"⚠️ OpenAI 请求失败，将回退选择 A: {exc}")
        logger.exception("LLM 请求失败（%.2fs 后）", time.monotonic() - started_at)
    return []

def correct_and_update_bank(wrong_questions, bank_file):
    global unknown_questions
    print(f"发现 {len(wrong_questions)} 道错题")
    # === 更新题库（保存为文本列表，支持多选） ===
    if os.path.exists(bank_file):
        with open(bank_file, "r", encoding="utf-8") as f:
            my_bank = json.load(f)
    else:
        my_bank = {}
        
    bank_changed = False
    confirmed_llm_entries = 0
    for k,v in unknown_questions.items():
        if k not in my_bank:
            my_bank[k] = v
            bank_changed = True
            confirmed_llm_entries += 1
            logger.info("模型答案已确认正确，写入题库: %r", k[:80])
        
    new_entries = 0
    for q in wrong_questions:
        stem = q["stem"]
        stem = stem.replace(" ", "").replace(" ","")

        # 拿到正确答案的字母串，如 "A,B,D"
        correct_letters = q.get("correctAnswer") or ""
        letters = [c.strip() for c in correct_letters.split(",") if c.strip()]

        # 把字母转成文本
        correct_texts = []
        mapping = {"A": "optiona", "B": "optionb", "C": "optionc", "D": "optiond"}
        for l in letters:
            opt_key = mapping.get(l.upper())
            if opt_key and q.get(opt_key):
                correct_texts.append(q[opt_key])

        # 存入题库
        if stem and correct_texts:
            my_bank[stem] = correct_texts
            new_entries += 1
            bank_changed = True
            logger.info("模型答案不正确，已用错题接口答案更新题库: %r", stem[:80])

    if bank_changed:
        with open(bank_file, "w", encoding="utf-8") as f:
            json.dump(my_bank, f, ensure_ascii=False, indent=2)
        print(f"📚 题库已更新：模型确认 {confirmed_llm_entries} 道，错题修正 {new_entries} 道")
    else:
        print("📚 没有新错题需要更新题库")

@debug
def extract_questions(page):
    stem_el = page.locator("span.stem").nth(0)
    # 获取题干完整文本
    full_text = stem_el.inner_text().strip()
    # 获取题型
    qtype = stem_el.locator("span.grey").inner_text().strip("()")
    # 去掉题型后的题干
    question_text = full_text.replace(f"({qtype})", "")
    question_text = question_text.split("：", 1)[1].strip()
    question_text = question_text.replace(" ","")

    question = {
        "full_text": full_text,
        "type": qtype,   # 多选题 / 单选题 / 判断题
        "text": question_text.strip()
    }

    return question

@debug
def parse_options(page):
    """
    解析当前页的一道题目的所有选项，返回字典 { "A": "内容", "B": "内容", ... }
    """
    options = {}
    # 每个选项外层 span
    option_nodes = page.locator("span.ant-form-item-children")

    count = option_nodes.count()
    for i in range(1, count):
        node = option_nodes.nth(i)

        # 提取 input 的 value (A/B/C/…)
        value = node.locator("input").get_attribute("value")

        # 提取文字描述（span.ml6）
        text_nodes = node.locator("span.ml6")
        if text_nodes.count() > 0:
            text = text_nodes.inner_text().strip()
        else:
            text = ""  # 以防有的选项没有文字描述

        if value:
            options[value] = text

    return options

with sync_playwright() as p:
    # This will launch a new browser, create a context and page. When making HTTP
    # requests with the internal APIRequestContext (e.g. `context.request` or `page.request`)
    # it will automatically set the cookies to the browser page and vice versa.
    browser = p.chromium.launch(headless=False)
    context = browser.new_context()
    page = context.new_page()
    page.goto(URL)
    finish_submit = False
    
    def filter_request(request):
        global exam_id, header
        if request.url.startswith(URL):
            if request.post_data:
                try:
                    tmp = eval(request.post_data).get('id')   
                    if tmp is not None:
                        exam_id = tmp
                        print(f"✅考试ID: {exam_id}")
                    header = request.headers
                except:
                    exam_id = None
                    
    def fliter_response(response):
        global finish_submit
        if finish_submit:
            resp = response.json()
            if resp.get("code") == 200 and resp.get("result") is not None:
                try:
                    score = resp["result"]["score"]
                    qualified = resp["result"]["isQualified"]
                    print(f"✅本次得分: {score}, 是否合格: {'是' if qualified == '1' else '否'}")
                except:
                    print("❌ 获取分数失败")
            
    page.on("request", filter_request)
    page.on("response", fliter_response)
    page.get_by_text("我的考试").click(timeout=300000)
    
    runs = args.runs if args.mode == 2 else 1
    for idx in range(runs):
        finish_submit = False
        if args.mode == 2:
            page.get_by_text("模拟考试").nth(1).click()
        else:
            page.get_by_text("正式考试").nth(1).click()
        page.get_by_role("button", name="确 定").click()
        if os.path.exists(args.bank):
            with open(args.bank, "r", encoding="utf-8") as f:
                my_bank = json.load(f)
        else:
            my_bank = {}
        while True:
            ques = extract_questions(page)
            opts = parse_options(page)
            chosen = solve_ques(ques, opts, my_bank)
            
            for c in chosen: 
                radio = page.locator(f'input[value="{c}"]').first
                radio.wait_for(state="visible")
                radio.click()   
            try:
                page.get_by_text("下一题").click(timeout=1000)
            except:
                break
        
        page.get_by_role("button", name="提 交").click()
        page.get_by_role("button", name="确 定").click()
        finish_submit = True
        page.wait_for_timeout(100)
        
        page.get_by_role("button", name="知道了").click()   
       
        _t = int(time.time())
        header['x-timestamp'] = str(int(time.time()*1000))
        wrong_resp = page.request.get(
            url = WRONG_URL.format(t=_t, exam_id=exam_id, tp=2),
            headers=header,
            data=f'_t={_t}&id={exam_id}&type={args.mode}',
        )
        assert wrong_resp.ok, "❌ 获取错题集失败"
        wrong_questions = wrong_resp.json().get("result", [])
        correct_and_update_bank(wrong_questions, args.bank)
        
    page.wait_for_timeout(3000)
    browser.close()
    sys.exit(0)

            
