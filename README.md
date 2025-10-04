# # 🏫 南京大学计算机实验室安全测试全自动脚本 v2

## 功能
利用python脚本，在手动填充cookies，token等信息后，实现自动的网上答题(aqxx.nju.edu.cn)功能。

📚 本脚本已经预先设置了针对计算机实验安全的题库(config.json)，并提供题库训练功能。

> [!TIP]
> 我们强烈建议同学们仔细阅读使用方法。对于非计算机系学生或者非2025级学生，请阅读 [题库训练](README.md#题库训练)！我们推荐所有同学尝试模拟考试，模拟考试运行成功后再进行测试！

## 使用方法 🚀

安装playwright库：
```bash
pip install playwright -i https://pypi.tuna.tsinghua.edu.cn/simple
playwright install
```

**进入脚本所在目录**，执行脚本，脚本启动后在弹出的浏览器界面输入统一身份认证账号，密码，验证码，登录aqxx.nju.edu.cn，然后**什么都不要做**，千万不要点击浏览器上任何内容！千万不要点击任何内容！千万不要点击任何内容！

```bash
python helper_v2.py --bank bank.json --runs 1 --mode 2
```

`--mode 2`对应模拟考试，当模拟考试成绩足够理想，可以将`mode`设置为`1`，开启正式考试模式：

```bash
python helper_v2.py --bank bank.json --mode 1
```


## 题库训练

```bash
cd helper_v2
python helper_v2.py --bank bank.json --runs 10 --mode 2
```

## 题库使用

本项目中含有题库文件`bank.json`，可以直接用于题目搜索，由于作者偷懒，当在题库中查询不到题目时，请选择`A`选项。