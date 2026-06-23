import time, redis

r = redis.Redis(host='172.17.0.1', port=6379, password="", db=0)
REDIS_HOST = '172.17.0.1'
REDIS_PORT = 6379
REDIS_PASSWORD = ''
REDIS_DB = 0
redis_conn = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, password=REDIS_PASSWORD, db=REDIS_DB)

while True:
    t0 = time.time()
    # 添加一个全新的、无缓存、不同连接对象的读取
    raw_r = redis.Redis(host='172.17.0.1', port=6379, db=0)
    val_new = raw_r.get('switch_satellite')
    # 同时用你原始的连接对象读取
    val_original = redis_conn.get('switch_satellite')
    print(f"t={t0:.3f} | original={val_original} | new_conn={val_new}")
    time.sleep(0.1)