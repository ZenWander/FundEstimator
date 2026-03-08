#!/usr/bin/env bash
set -eo pipefail

cd "$(dirname "$0")"

# 颜色输出
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
NC='\033[0m' # No Color

ENV_NAME="fund-monitor"
PORT=5000

# 第一准则：只使用 Conda 环境，绝不触碰系统 Python
# 所有 Python 命令都通过 conda run -n ${ENV_NAME} 执行

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}    基金实时净值估算器 一键启动${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""
echo -e "${YELLOW}环境: Conda ${ENV_NAME}${NC}"
echo ""

# 检查 conda 是否安装
if ! command -v conda >/dev/null 2>&1; then
    echo -e "${RED}错误: 未找到 Conda${NC}"
    echo "请先安装 Miniconda 或 Anaconda"
    exit 1
fi

# 检查/创建 conda 环境
echo -e "${YELLOW}[1/4]${NC} 检查 Conda 环境..."

if conda env list | grep -q "^${ENV_NAME}\b"; then
    echo -e "  ${GREEN}✓${NC} Conda 环境 '${ENV_NAME}' 已存在"
else
    echo -e "  ${YELLOW}创建 Conda 环境 '${ENV_NAME}'...${NC}"
    conda create -n ${ENV_NAME} python=3.11 -y
    echo -e "  ${GREEN}✓${NC} Conda 环境创建完成"
fi

# 所有 Python 命令都通过 conda run 执行，确保隔离系统 Python
PYTHON_CMD="conda run -n ${ENV_NAME} --no-capture-output python"

echo ""

# 检查并安装依赖
echo -e "${YELLOW}[2/4]${NC} 检查依赖包..."
if $PYTHON_CMD -c "import flask, pandas, akshare" 2>/dev/null; then
    echo -e "  ${GREEN}✓${NC} 依赖包已安装"
else
    echo -e "  ${YELLOW}安装依赖包到 Conda 环境...${NC}"
    $PYTHON_CMD -m pip install -q -r requirements.txt
    echo -e "  ${GREEN}✓${NC} 依赖包安装完成"
fi

echo ""

# 检查数据文件
echo -e "${YELLOW}[3/4]${NC} 检查数据文件..."
if [ ! -f "funds.json" ]; then
    echo '{}' > funds.json
    echo -e "  ${GREEN}✓${NC} 已创建 funds.json"
fi

echo ""

# 强制终止占用端口的进程
echo -e "${YELLOW}[4/5]${NC} 清理旧进程..."
PID=$(lsof -ti:${PORT} 2>/dev/null || true)
if [ -n "$PID" ]; then
    echo -e "  ${YELLOW}发现占用端口 ${PORT} 的进程 (PID: ${PID})${NC}"
    kill -9 $PID 2>/dev/null || true
    echo -e "  ${GREEN}✓${NC} 已强制终止旧进程"
    sleep 1
else
    echo -e "  ${GREEN}✓${NC} 端口 ${PORT} 空闲"
fi

echo ""

# 启动服务
echo -e "${YELLOW}[5/5]${NC} 启动服务..."
echo ""
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${GREEN}  服务已启动！${NC}"
echo -e "${GREEN}  访问地址: ${YELLOW}http://127.0.0.1:${PORT}${NC}"
echo -e "${GREEN}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""
echo -e "按 ${RED}Ctrl+C${NC} 停止服务"
echo ""

# 启动 Flask API（使用 conda run 确保环境隔离）
exec $PYTHON_CMD api.py
