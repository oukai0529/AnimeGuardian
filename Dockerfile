# 1. 使用官方轻量级 Python 镜像
FROM python:3.10-slim

# 2. 设置时区为上海 (防止日志时间不对)
ENV TZ=Asia/Shanghai
RUN ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone

# 3. 关键步骤：安装系统级依赖 (7z)
# 这一步非常重要，因为 AutoArchive 需要调用 7z 命令
RUN apt-get update && \
    apt-get install -y p7zip-full && \
    rm -rf /var/lib/apt/lists/*

# 4. 设置工作目录
WORKDIR /app

# 5. 复制依赖清单并安装 Python 库
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 6. 复制所有代码到容器里
COPY . .

# 7. (可选) 声明数据卷，告诉用户这几个目录需要挂载
# /app/config.json -> 配置文件
# /app/local_keys_db.json -> 密码本
# /downloads -> 下载目录
VOLUME ["/app/config", "/downloads"]

# 8. 启动命令
CMD ["python", "main.py"]