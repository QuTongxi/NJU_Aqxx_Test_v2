# # 🏫 南京大学计算机实验室安全测试全自动脚本 v2

## 功能
利用python脚本，在手动填充cookies，token等信息后，实现自动的网上答题(aqxx.nju.edu.cn)功能。

📚 本脚本已经预先设置了针对计算机实验安全的题库(config.json)，并提供题库训练功能。

> [!TIP]
> 我们强烈建议同学们仔细阅读使用方法。对于非计算机系学生或者非2025级学生，请阅读 [题库训练](README.md#题库训练)！我们推荐所有同学尝试模拟考试，模拟考试运行成功后再进行测试！

## 使用方法 🚀

在 Conda 环境中安装依赖和 Chromium 浏览器：
```bash
conda activate base
python -m pip install -r requirements.txt
python -m playwright install chromium
```

**进入脚本所在目录**，执行脚本，脚本启动后在弹出的浏览器界面输入统一身份认证账号，密码，验证码，登录aqxx.nju.edu.cn，然后**什么都不要做**，千万不要点击浏览器上任何内容！千万不要点击任何内容！千万不要点击任何内容！

```bash
python helper_v2.py --bank bank.json --runs 1 --mode 2
```

`--mode 2`对应模拟考试，当模拟考试成绩足够理想，可以将`mode`设置为`1`，开启正式考试模式：

```bash
python helper_v2.py --bank bank.json --mode 1
```

## OpenAI 题库兜底

传入 `--llm` 后，脚本会在题库没有命中题目时，将题干和选项发送给 OpenAI，并只接受模型返回的选项字母。该逻辑位于两种模式共同使用的答题函数中，因此模拟考试和正式考试都会生效。未传入 API Key、模型请求失败或返回格式不正确时，脚本保持原来的行为，回退选择 `A`。

请将 API Key 保存在环境变量中，不要写进代码或提交到仓库：

```powershell
$env:OPENAI_API_KEY = "你的_API_Key"
python helper_v2.py --bank bank.json --runs 1 --mode 2 --llm --openai-model gpt-5.6-terra
```

也支持通过配置文件使用 OpenAI 官方 API。复制 `llm_config.example.json` 为本机的 `llm_config.json`，将 `apiKey` 换成你的 OpenAI API Key；该文件已被 `.gitignore` 忽略。示例使用 OpenAI 官方 API 和 `gpt-5.6-terra` 模型：

```json
{
  "baseURL": "https://api.openai.com/v1",
  "apiKey": "replace-with-your-openai-api-key",
  "model": "gpt-5.6-terra"
}
```

运行时显式指定该文件：

```powershell
python helper_v2.py --bank bank.json --mode 2 --runs 1 --llm --llm-config llm_config.json
```

每次运行会在当前目录写入 `helper_v2.log`。模型请求默认最多等待 30 秒、失败后重试 1 次；需要调整时可传入 `--llm-timeout 60 --llm-retries 0`。日志不会记录 API Key。

模型回答的未知题会等待本次考试结果确认：答对后自动写入题库；答错后会由错题接口返回的正确答案覆盖。模型不可用时回退的 `A` 不会写入题库。

也可直接传入 Key（不建议，因为命令历史可能会保留它）：

```bash
python helper_v2.py --mode 1 --llm --openai-api-key "你的_API_Key"
```

命令行参数优先于配置文件，配置文件优先于环境变量；兼容服务也可通过 `--openai-base-url` 单独指定地址。


## 题库训练

```bash
cd helper_v2
python helper_v2.py --bank bank.json --runs 10 --mode 2
```

## 题库使用

本项目中含有题库文件`bank.json`，可以直接用于题目搜索，由于作者偷懒，当在题库中查询不到题目时，请选择`A`选项。
