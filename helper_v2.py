import time, json, os, sys
import argparse
from playwright.sync_api import sync_playwright

URL = "https://aqxx.nju.edu.cn/"
WRONG_URL = "https://aqxx.nju.edu.cn/api/jeecg-boot/jcedutec/exam/unCorrect?_t={t}&id={exam_id}&type={tp}"

parser = argparse.ArgumentParser()
parser.add_argument("--mode", type=int, default=2, help="2: 模拟考试模式, 1: 正式考试模式")
parser.add_argument("--bank", type=str, default="bank.json", help="题库文件路径")
parser.add_argument("--runs", type=int, default=1, help="重复运行次数（仅模拟考试模式有效）")
parser.add_argument("--debug", action="store_true", help="开启调试模式")
args = parser.parse_args()

exam_id = None
unknown_questions = {}
DEBUG = args.debug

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
    
    if not chosen:
        unknown_questions[ques["text"]] = [opts['A']]
        chosen = ['A']
    return chosen

def correct_and_update_bank(wrong_questions, bank_file):
    global unknown_questions
    print(f"发现 {len(wrong_questions)} 道错题")
    # === 更新题库（保存为文本列表，支持多选） ===
    if os.path.exists(bank_file):
        with open(bank_file, "r", encoding="utf-8") as f:
            my_bank = json.load(f)
    else:
        my_bank = {}
        
    for k,v in unknown_questions.items():
        if k not in my_bank:
            my_bank[k] = v    
        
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

    if new_entries > 0:
        with open(bank_file, "w", encoding="utf-8") as f:
            json.dump(my_bank, f, ensure_ascii=False, indent=2)
        print(f"📚 题库已更新，新增 {new_entries} 道题")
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

            
