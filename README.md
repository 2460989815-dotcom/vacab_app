# VACB 背单词应用

基于 **Python (Flask) + MySQL** 的背单词网页,搜索直连 **有道云词典**,采用 **艾宾浩斯简化版间隔重复算法** 智能安排每日背诵任务。

## 功能

1. **单词搜索 → 直连有道云**:实时获取释义、英美音标、双语例句。
2. **多生词本管理**:创建多个 **命名** 生词本,各自独立设置 **每日新词上限** 和 **每日复习上限**。
3. **科学背诵机制**:每天自动安排「新词 + 到期复习词」,提交时按 *认识 / 模糊 / 不认识* 反馈,自动推算下次复习时间。
4. **熟练度统计**:每个单词都有 0-5 级熟练度、累计复习次数、对错计数;生词本显示掌握进度条。

## 背诵逻辑(简化版艾宾浩斯)

| 熟练度 | 下次复习间隔 | 状态 |
|------:|-------------|------|
| 0 | 1 分钟  | LEARNING |
| 1 | 10 分钟 | REVIEW |
| 2 | 1 天    | REVIEW |
| 3 | 2 天    | REVIEW |
| 4 | 4 天    | REVIEW |
| 5 | 7 天    | MASTERED(已掌握) |

- **认识** → 熟练度 +1,达到 5 视为掌握
- **模糊** → 熟练度不变,但缩短一半时间再次出现
- **不认识** → 熟练度归 0,1 分钟后重新背

每日任务:
- 新词配额 = `daily_new - 今日已学新词数`
- 复习配额 = `daily_review - 今日已复习次数`
- 复习池 = 状态为 LEARNING/REVIEW 且 `next_review_at <= now()` 的单词

## 项目结构

```
vacb/
├── app.py              # Flask 主程序及 API
├── db.py               # MySQL 连接封装
├── dictionary.py       # 有道云词典调用
├── srs.py              # 间隔重复算法(熟练度计算)
├── config.py           # 数据库连接配置
├── schema.sql          # 全新建库脚本
├── migrate.sql         # 旧库升级脚本(只增字段不丢数据)
├── requirements.txt
├── static/{style.css, common.js}
└── templates/
    ├── base.html
    ├── index.html      # 单词搜索
    ├── notebooks.html  # 生词本管理
    └── review.html     # 背诵
```

## 数据库表

- `notebooks` 生词本(含 daily_new、daily_review)
- `notebook_words` 单词条目(含 status、proficiency、next_review_at、correct_count、wrong_count 等)
- `study_logs` 每日学习日志(每生词本/每天一行)

## 运行步骤

### 1. 准备 MySQL

**全新使用** 在 PowerShell 中:

```powershell
mysql -u root -p
```

进入 mysql 后:

```sql
source d:/codehub/vacb/schema.sql;
```

**已经有旧版数据** 想保留单词,执行升级脚本即可:

```sql
USE vacb;
source d:/codehub/vacb/migrate.sql;
```

### 2. 配置 & 运行

```powershell
pip install -r requirements.txt
python app.py
```

修改 [config.py](config.py) 中的 MySQL 账号密码后访问 http://localhost:5000

## 使用流程

1. **生词本** 页 → 创建生词本 → 点击「设置」可调整每日新词/复习上限(默认 20 / 100)
2. **搜索** 页 → 搜单词 → 加入生词本(数据来自有道云)
3. **背诵** 页 → 选择生词本 → 看到当日待学/待复习数量 → 「开始背诵」
4. 每张卡片:点击或按空格显示释义,点击三按钮反馈
5. 全部完成会显示总结,熟练度达到 5 的单词标记为「已掌握」

## 快捷键(背诵页)

- `Space` 显示释义
- `1` 不认识
- `2` 模糊
- `3` 认识
