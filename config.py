# 数据库配置
# 修改为你自己的 MySQL 连接信息

DB_CONFIG = {
    'host': 'localhost',
    'port': 3306,
    'user': 'root',
    'password': '1234',
    'database': 'vacb',
    'charset': 'utf8mb4',
}

# 在线词典 API(有道开放词典 / 兜底)
# 如果本地词库没有该单词,程序会调用此接口
DICT_API_URL = 'https://dict.youdao.com/jsonapi'
