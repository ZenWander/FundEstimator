// ==================== 配置 ====================
// 所有基金均使用第三方估算数据，交易时段每分钟自动刷新
const API_BASE = '';
const REFRESH_INTERVAL = 60000; // 1分钟

// ==================== 状态 ====================
let funds = [];
let refreshTimer = null;      // 数据刷新定时器
let statusCheckTimer = null;  // 状态检查定时器
let statusData = null;

// ==================== 工具函数 ====================
// 格式化季度：2025年1季度股票投资明细 -> 2025Q1
function formatQuarter(quarterStr) {
    if (!quarterStr) return '';
    const match = quarterStr.match(/(\d{4})年(\d)季度/);
    if (!match) return quarterStr;
    return `${match[1]}Q${match[2]}`;
}

function showMessage(containerId, message, type = 'info') {
    const container = document.getElementById(containerId);
    if (!container) return;

    container.innerHTML = `<div class="message ${type}">${message}</div>`;
    setTimeout(() => {
        container.innerHTML = '';
    }, 5000);
}

function formatChange(val) {
    if (val === null || val === undefined) {
        return { text: '-', cls: 'na' };
    }
    const num = parseFloat(val);
    if (isNaN(num)) {
        return { text: '-', cls: 'na' };
    }
    if (num > 0) {
        return { text: `${num.toFixed(2)}%`, cls: 'pos' };
    }
    if (num < 0) {
        return { text: `${num.toFixed(2)}%`, cls: 'neg' };
    }
    return { text: `0.00%`, cls: 'zero' };
}

// ==================== API 调用 ====================
async function api(url, options = {}) {
    try {
        const response = await fetch(API_BASE + url, {
            ...options,
            headers: {
                'Content-Type': 'application/json',
                ...options.headers
            }
        });

        // 先检查响应状态
        if (!response.ok) {
            // 尝试解析 JSON 错误信息
            let errorMsg = `请求失败 (${response.status})`;
            try {
                const data = await response.json();
                if (data.error) {
                    errorMsg = data.error;
                }
            } catch (e) {
                // 如果不是 JSON，使用默认错误信息
                errorMsg = `请求失败 (${response.status} ${response.statusText})`;
            }
            throw new Error(errorMsg);
        }

        // 解析 JSON 响应
        const data = await response.json();
        return data;
    } catch (error) {
        console.error('API Error:', error);
        throw error;
    }
}

// ==================== 状态更新 ====================
async function updateStatus() {
    try {
        statusData = await api('/api/status');
        const dot = document.getElementById('statusDot');
        const text = document.getElementById('statusText');

        if (statusData.is_trading) {
            dot.classList.add('trading');
            text.textContent = '交易时段';
        } else if (statusData.in_lunch) {
            dot.classList.remove('trading');
            text.textContent = '午休时段';
        } else {
            dot.classList.remove('trading');
            text.textContent = '非交易时段';
        }
    } catch (error) {
        document.getElementById('statusText').textContent = '状态获取失败';
    }
}

// ==================== 基金列表管理 ====================
async function loadFunds() {
    try {
        funds = await api('/api/funds');
        renderFundList();
    } catch (error) {
        showMessage('manageMessage', `加载基金列表失败：${error.message}`, 'error');
    }
}

function renderFundList() {
    const container = document.getElementById('fundList');

    if (funds.length === 0) {
        container.innerHTML = '<div class="empty-state">暂无基金，请搜索添加</div>';
        return;
    }

    container.innerHTML = funds.map(fund => `
        <div class="fund-item" data-code="${fund.code}">
            <div class="fund-info">
                <div class="fund-name">${fund.name}</div>
                <div class="fund-meta">
                    ${fund.code} ·
                    <span class="tag">${fund.type || '其他'}</span>
                    ${fund.update_time ? `· 更新于 ${fund.update_time}` : ''}
                </div>
            </div>
            <div class="fund-actions">
                <button class="danger" onclick="deleteFund('${fund.code}')">删除</button>
            </div>
        </div>
    `).join('');
}

// ==================== 搜索功能 ====================
let searchTimer = null;

document.getElementById('searchInput').addEventListener('input', function() {
    const query = this.value.trim();
    const resultsDiv = document.getElementById('searchResults');

    clearTimeout(searchTimer);

    if (query.length < 2) {
        resultsDiv.classList.remove('show');
        return;
    }

    searchTimer = setTimeout(async () => {
        try {
            const results = await api(`/api/search?q=${encodeURIComponent(query)}&limit=10`);

            if (results.length === 0) {
                resultsDiv.innerHTML = '<div class="search-result-item">未找到匹配基金</div>';
            } else {
                resultsDiv.innerHTML = results.map(r => `
                    <div class="search-result-item" onclick="selectFund('${r.code}', '${r.name.replace(/'/g, "\\'")}')">
                        <span class="search-result-code">${r.code}</span>
                        <span class="search-result-name">${r.name}</span>
                        ${r.type ? `<span class="search-result-type">${r.type}</span>` : ''}
                    </div>
                `).join('');
            }

            resultsDiv.classList.add('show');
        } catch (error) {
            console.error('Search error:', error);
        }
    }, 300);
});

// 点击外部关闭搜索结果
document.addEventListener('click', function(e) {
    if (!e.target.closest('.search-bar')) {
        document.getElementById('searchResults').classList.remove('show');
    }
});

let selectedFundCode = '';

function selectFund(code, name) {
    selectedFundCode = code;
    document.getElementById('searchInput').value = `${code} ${name}`;
    document.getElementById('searchResults').classList.remove('show');
}

// 确保函数在全局作用域可用（onclick 属性需要）
window.selectFund = selectFund;

// ==================== 添加基金 ====================
document.getElementById('addBtn').addEventListener('click', async function() {
    const input = document.getElementById('searchInput');
    let code = input.value.trim();

    // 尝试提取6位代码
    const match = code.match(/\d{6}/);
    if (match) {
        code = match[0];
    }

    if (!code) {
        showMessage('manageMessage', '请输入基金代码或选择搜索结果', 'error');
        return;
    }

    try {
        this.disabled = true;
        this.textContent = '添加中...';

        const result = await api('/api/funds', {
            method: 'POST',
            body: JSON.stringify({ code })
        });

        showMessage('manageMessage', result.message, 'success');
        input.value = '';
        selectedFundCode = '';

        await loadFunds();
        await loadQuote(true); // 强制刷新数据
    } catch (error) {
        showMessage('manageMessage', error.message, 'error');
    } finally {
        this.disabled = false;
        this.textContent = '添加';
    }
});

// ==================== 删除基金 ====================
async function deleteFund(code) {
    console.log('deleteFund called with code:', code);
    if (!confirm(`确定要删除基金 ${code} 吗？`)) {
        return;
    }

    try {
        console.log('Sending DELETE request to:', `/api/funds/${code}`);
        const result = await api(`/api/funds/${code}`, {
            method: 'DELETE'
        });

        console.log('Delete result:', result);
        showMessage('manageMessage', result.message, 'success');
        await loadFunds();
        await loadQuote(true);
    } catch (error) {
        console.error('Delete error:', error);
        showMessage('manageMessage', error.message, 'error');
    }
}

// 确保 deleteFund 在全局作用域可用
window.deleteFund = deleteFund;

// ==================== 刷新信息 ====================
document.getElementById('refreshBtn').addEventListener('click', async function() {
    try {
        this.disabled = true;
        this.textContent = '刷新中...';

        // 1. 先清除缓存（确保获取最新数据）
        try {
            await api('/api/cache/clear', { method: 'POST' });
        } catch (e) {
            // 忽略缓存清除错误，继续执行
        }

        // 2. 重新加载基金列表和行情
        await loadFunds();
        await loadQuote(true);

        showMessage('manageMessage', '刷新成功', 'success');
    } catch (error) {
        showMessage('manageMessage', error.message, 'error');
    } finally {
        this.disabled = false;
        this.textContent = '刷新';
    }
});


// ==================== 实时估算 ====================
async function loadQuote(force = false) {
    try {
        // 在重新渲染前，记录当前展开的基金代码列表
        const container = document.getElementById('quoteList');
        const expandedCodes = Array.from(container.querySelectorAll('.quote-item.expanded'))
            .map(item => item.dataset.code);

        const data = await api(`/api/quote?force=${force}`);

        // 更新日期标签
        document.getElementById('estimateDate').textContent = data.date_label;
        document.getElementById('fundDate').textContent = data.yesterday_date_label || data.date_label;

        // 更新行情列表
        if (data.rows.length === 0) {
            container.innerHTML = '<div class="empty-state">暂无基金，请前往管理页面添加</div>';
            return;
        }

        container.innerHTML = data.rows.map(row => {
            const est = formatChange(row.third_party_estimate);
            const yd = formatChange(row.yesterday);
            const isExpanded = expandedCodes.includes(row.code);

            // 格式化单位净值
            const navText = row.nav ? `单位净值 ${row.nav}` : '';

            return `
                <div class="quote-item ${isExpanded ? 'expanded' : ''}" data-code="${row.code}">
                    <div class="quote-item-left">
                        <div class="quote-name toggle-detail-btn">
                            ${row.name}
                            <span class="quote-code">${row.code}</span>
                            <span class="quote-expand-icon">${isExpanded ? '▲' : '▼'}</span>
                        </div>
                        <div class="quote-info-row">
                            <span class="quote-type">${row.type || '-'}</span>
                            ${navText ? `<span class="quote-nav">${navText}</span>` : ''}
                        </div>
                    </div>
                    <div class="quote-item-right">
                        <div class="estimate-column">
                            <div class="quote-estimate ${est.cls}">${est.text}</div>
                        </div>
                        <div class="yesterday-column">
                            <div class="quote-yesterday ${yd.cls}">${yd.text}</div>
                        </div>
                    </div>
                    <div class="quote-item-detail-wrapper">
                        <div class="fund-detail-card" id="detail-${row.code}">
                            ${isExpanded ? '<div style="text-align: center; color: var(--app-muted); padding: 2rem;"><span class="loading"></span> 加载中...</div>' : ''}
                        </div>
                    </div>
                </div>
            `;
        }).join('');

        // 设置事件委托：只有点击基金名称区域才展开/收起
        container.querySelectorAll('.toggle-detail-btn').forEach(btn => {
            btn.addEventListener('click', function(e) {
                const quoteItem = this.closest('.quote-item');
                const code = quoteItem.dataset.code;
                toggleFundDetail(code);
            });
        });

        // 恢复之前展开的基金详情
        for (const code of expandedCodes) {
            await toggleFundDetail(code);
        }

        // 更新时间
        const now = new Date();
        document.getElementById('lastUpdate').textContent = `更新于 ${now.toLocaleTimeString()}`;

        // 显示警告
        if (data.warnings && data.warnings.length > 0) {
            showMessage('quoteMessage', data.warnings.join('；'), 'info');
        }
    } catch (error) {
        showMessage('quoteMessage', `获取数据失败：${error.message}`, 'error');
    }
}

// ==================== 基金详情 ====================
// 存储已加载的基金详情缓存
const fundDetailCache = new Map();

async function toggleFundDetail(code) {
    const quoteItem = document.querySelector(`.quote-item[data-code="${code}"]`);
    const detailCard = document.getElementById(`detail-${code}`);

    if (!quoteItem || !detailCard) return;

    const isExpanded = quoteItem.classList.contains('expanded');

    if (isExpanded) {
        // 收起 - 清理图表实例
        quoteItem.classList.remove('expanded');
        detailCard.classList.remove('show');
        cleanupChart(code);
    } else {
        // 先关闭其他展开的卡片
        document.querySelectorAll('.quote-item.expanded').forEach(item => {
            const otherCode = item.dataset.code;
            if (otherCode !== code) {
                item.classList.remove('expanded');
                const otherCard = document.getElementById(`detail-${otherCode}`);
                if (otherCard) otherCard.classList.remove('show');
                cleanupChart(otherCode);
            }
        });

        // 展开
        quoteItem.classList.add('expanded');

        // 如果缓存中有数据，直接显示
        if (fundDetailCache.has(code)) {
            renderFundDetail(code, fundDetailCache.get(code));
            detailCard.classList.add('show');
            return;
        }

        // 否则加载数据
        try {
            detailCard.innerHTML = `
                <div style="text-align: center; color: var(--app-muted); padding: 2.5rem;">
                    <span class="loading"></span> 加载中...
                </div>
            `;
            detailCard.classList.add('show');

            const detail = await api(`/api/funds/${code}/detail`);
            fundDetailCache.set(code, detail);
            renderFundDetail(code, detail);
        } catch (error) {
            detailCard.innerHTML = `
                <div style="text-align: center; color: var(--fund-pos); padding: 2.5rem;">
                    <div>加载失败</div>
                    <div style="font-size: 0.8rem; margin-top: 0.5rem;">${error.message}</div>
                </div>
            `;
        }
    }
}

// 存储ECharts实例
const chartInstances = new Map();

// 绘制净值走势折线图（ECharts实现）
function drawNavTrendsChart(code, period) {
    const container = document.getElementById(`nav-trends-${code}`);
    if (!container) return;

    const data = window.navTrendsData && window.navTrendsData[code] && window.navTrendsData[code][period];
    if (!data || !Array.isArray(data) || data.length === 0) return;

    // 获取样式颜色
    const computedStyle = getComputedStyle(document.body);
    const accentColor = computedStyle.getPropertyValue('--app-accent').trim() || '#2563eb';
    const textColor = computedStyle.getPropertyValue('--app-muted').trim() || '#64748b';
    const gridColor = computedStyle.getPropertyValue('--app-border').trim() || 'rgba(15, 23, 42, 0.12)';
    const bgColor = computedStyle.getPropertyValue('--app-bg-2').trim() || '#ffffff';

    // 检测是否为移动端
    const isMobile = window.innerWidth < 600;

    // 销毁旧实例
    if (chartInstances.has(code)) {
        chartInstances.get(code).dispose();
    }

    // 创建ECharts实例
    const chart = echarts.init(container);
    chartInstances.set(code, chart);

    // 准备数据
    const dates = data.map(d => d.date);
    const navValues = data.map(d => d.nav);

    // 计算X轴间隔（移动端减少标签密度）
    const interval = isMobile ? Math.ceil(dates.length / 4) : 'auto';

    const option = {
        // 动画配置
        animation: false,
        // 网格配置
        grid: {
            left: isMobile ? '12%' : '8%',
            right: '4%',
            top: '8%',
            bottom: isMobile ? '15%' : '10%',
            containLabel: false
        },
        // 提示框配置（十字准星）
        tooltip: {
            trigger: 'axis',
            axisPointer: {
                type: 'cross',
                crossStyle: {
                    color: accentColor,
                    width: 1
                },
                label: {
                    show: false
                },
                lineStyle: {
                    color: accentColor,
                    width: 1,
                    type: 'dashed',
                    opacity: 0.6
                }
            },
            backgroundColor: bgColor,
            borderColor: gridColor,
            borderWidth: 1,
            textStyle: {
                color: textColor,
                fontSize: isMobile ? 11 : 12
            },
            formatter: function(params) {
                const dataIndex = params[0].dataIndex;
                const date = dates[dataIndex];
                const nav = navValues[dataIndex];
                const dayGrowth = data[dataIndex].day_growth;
                const growthText = dayGrowth !== null && dayGrowth !== undefined
                    ? (dayGrowth > 0 ? `+${dayGrowth.toFixed(2)}%` : `${dayGrowth.toFixed(2)}%`)
                    : '-';
                const growthColor = dayGrowth > 0 ? '#e11d48' : dayGrowth < 0 ? '#16a34a' : textColor;
                return `
                    <div style="padding: 4px 8px;">
                        <div style="margin-bottom: 4px; font-weight: 500;">${date}</div>
                        <div>净值: ${nav}</div>
                        <div style="color: ${growthColor}">涨跌: ${growthText}</div>
                    </div>
                `;
            }
        },
        // X轴配置
        xAxis: {
            type: 'category',
            data: dates,
            boundaryGap: false,
            axisLine: {
                lineStyle: {
                    color: gridColor
                }
            },
            axisLabel: {
                color: textColor,
                fontSize: isMobile ? 10 : 11,
                interval: interval,
                formatter: function(value) {
                    // 简写日期格式：03-06
                    return value.slice(5);
                }
            },
            axisTick: {
                show: false
            }
        },
        // Y轴配置（自适应）
        yAxis: {
            type: 'value',
            scale: true,  // 不强制从0开始
            axisLine: {
                show: false
            },
            axisTick: {
                show: false
            },
            axisLabel: {
                color: textColor,
                fontSize: isMobile ? 10 : 11,
                formatter: function(value) {
                    return value.toFixed(isMobile ? 3 : 4);
                }
            },
            splitLine: {
                lineStyle: {
                    color: gridColor,
                    width: 1
                }
            }
        },
        // 数据系列配置
        series: [{
            name: '单位净值',
            type: 'line',
            smooth: true,
            symbol: 'none',  // 默认不显示圆点
            symbolSize: 6,
            showSymbol: false,  // 触摸时才显示圆点
            emphasis: {
                focus: 'series',
                scale: true,
                itemStyle: {
                    color: accentColor,
                    borderColor: '#fff',
                    borderWidth: 2
                }
            },
            itemStyle: {
                color: accentColor
            },
            lineStyle: {
                color: accentColor,
                width: 2
            },
            areaStyle: {
                color: {
                    type: 'linear',
                    x: 0,
                    y: 0,
                    x2: 0,
                    y2: 1,
                    colorStops: [{
                        offset: 0,
                        color: accentColor + '20'  // 渐变填充
                    }, {
                        offset: 1,
                        color: accentColor + '00'
                    }]
                }
            },
            data: navValues
        }]
    };

    chart.setOption(option);

    // 响应式调整
    let resizeTimer;
    const resizeHandler = () => {
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(() => {
            chart.resize();
        }, 100);
    };
    window.addEventListener('resize', resizeHandler);

    // 保存resize处理器以便清理
    container._resizeHandler = resizeHandler;
}

// 切换净值走势时间范围
function switchNavTrendsChart(code, period) {
    // 更新按钮状态
    const container = document.getElementById(`nav-trends-${code}`);
    if (!container) return;

    const buttons = container.parentElement.querySelectorAll('.period-btn');
    buttons.forEach(btn => {
        if (btn.textContent.trim() === period) {
            btn.classList.add('active');
        } else {
            btn.classList.remove('active');
        }
    });

    // 重新绘制图表
    drawNavTrendsChart(code, period);
}

// 清理图表实例（在详情卡片关闭时调用）
function cleanupChart(code) {
    if (chartInstances.has(code)) {
        const chart = chartInstances.get(code);
        const container = document.getElementById(`nav-trends-${code}`);
        if (container && container._resizeHandler) {
            window.removeEventListener('resize', container._resizeHandler);
        }
        chart.dispose();
        chartInstances.delete(code);
    }
}

// 确保函数在全局作用域可用
window.drawNavTrendsChart = drawNavTrendsChart;
window.switchNavTrendsChart = switchNavTrendsChart;

// ==================== 详情渲染组件 ====================

// 组件：基本信息
function renderBasicInfo(detail) {
    if (!detail.establish_date && !detail.scale && !detail.manager) return '';

    let html = `<div class="fund-detail-section">
        <div class="fund-detail-section-title">基本信息</div>
        <div class="fund-detail-grid">`;

    if (detail.establish_date) html += `<div class="fund-detail-item"><span class="fund-detail-label">成立日期</span><span class="fund-detail-value">${detail.establish_date}</span></div>`;
    if (detail.scale) html += `<div class="fund-detail-item"><span class="fund-detail-label">净资产规模</span><span class="fund-detail-value">${detail.scale}</span></div>`;
    if (detail.manager) html += `<div class="fund-detail-item"><span class="fund-detail-label">基金经理</span><span class="fund-detail-value">${detail.manager}</span></div>`;

    html += `</div></div>`;
    return html;
}

// 组件：净值信息（已移除，单位净值在卡片上显示）

// 组件：费率信息
function renderFeeInfo(detail) {
    // 去除"（每年）"后缀并整理数据
    const cleanFee = (fee) => {
        if (!fee || fee === '---（每年）') return null;
        return fee.replace('（每年）', '').replace('(每年)', '');
    };

    const management = cleanFee(detail.management_fee);
    const custody = cleanFee(detail.custody_fee);
    const sales = cleanFee(detail.sales_service_fee);

    if (!management && !custody && !sales) return '';

    let html = `<div class="fund-detail-section">
        <div class="fund-detail-section-title">费率信息</div>
        <div class="fund-detail-table-wrapper"><table class="fund-detail-table">
            <thead><tr><th>费用类型</th><th>费率</th></tr></thead>
            <tbody>`;

    if (management) html += `<tr><td>管理费</td><td>${management}</td></tr>`;
    if (custody) html += `<tr><td>托管费</td><td>${custody}</td></tr>`;
    if (sales) html += `<tr><td>销售服务费</td><td>${sales}</td></tr>`;

    html += `</tbody></table></div></div>`;
    return html;
}

// 组件：业绩比较基准
function renderBenchmark(detail) {
    let html = '';

    if (detail.benchmark && detail.benchmark !== '该基金暂未披露业绩比较基准') {
        html += `<div class="fund-detail-section">
            <div class="fund-detail-section-title">业绩比较基准</div>
            <div class="fund-detail-value">${detail.benchmark}</div>
        </div>`;
    }
    if (detail.tracking_target && detail.tracking_target !== '该基金无跟踪标的') {
        html += `<div class="fund-detail-section">
            <div class="fund-detail-section-title">跟踪标的</div>
            <div class="fund-detail-value">${detail.tracking_target}</div>
        </div>`;
    }
    return html;
}

// 组件：净值走势
function renderNavTrendsSection(code, detail) {
    const navTrendsData = detail.nav_trends || {};
    const availablePeriods = Object.keys(navTrendsData);
    if (availablePeriods.length === 0) return '';

    const defaultPeriod = detail.nav_trends_default || availablePeriods[0];

    let html = `<div class="fund-detail-section">
        <div class="fund-detail-section-title">近期净值走势</div>
        <div class="period-selector">`;

    // 生成时间范围按钮
    availablePeriods.forEach(period => {
        const isActive = period === defaultPeriod ? 'active' : '';
        html += `<button class="period-btn ${isActive}" onclick="switchNavTrendsChart('${code}', '${period}')">${period}</button>`;
    });

    html += `</div>
        <div class="nav-trends-legend">
            <div class="legend-item"><div class="legend-color legend-nav"></div><span>单位净值</span></div>
        </div>
        <div class="nav-trends-chart" id="nav-trends-${code}"></div>
    </div>`;

    // 存储数据以便后续绘制
    if (!window.navTrendsData) {
        window.navTrendsData = {};
    }
    window.navTrendsData[code] = navTrendsData;

    // 延迟绘制图表，确保DOM已渲染
    setTimeout(() => {
        drawNavTrendsChart(code, defaultPeriod);
    }, 100);

    return html;
}

// 组件：股票持仓
function renderStockHoldings(detail) {
    if (!detail.top_stocks || !Array.isArray(detail.top_stocks) || detail.top_stocks.length === 0) return '';

    // 提取并格式化季度信息（取第一个有季度信息的股票）
    const quarter = detail.top_stocks.find(s => s && s.quarter)?.quarter || '';
    const quarterText = quarter ? `（${formatQuarter(quarter)}）` : '';

    let html = `<div class="fund-detail-section">
        <div class="fund-detail-section-title">重仓股票${quarterText}</div>
        <div class="fund-detail-table-wrapper"><table class="fund-detail-table">
            <thead><tr><th>股票代码</th><th>股票名称</th><th>占净值比例</th><th>较上期</th></tr></thead>
            <tbody>`;

    detail.top_stocks.forEach(stock => {
        if (stock && stock.name) {
            // 处理较上期变化
            let changeClass = '';
            let changeText = stock.change || '-';

            if (stock.change && stock.change !== '新进' && stock.change !== '-') {
                // 后端已返回带符号的值，如 "+0.50" 或 "-0.66"
                const numChange = parseFloat(stock.change);
                if (!isNaN(numChange)) {
                    if (numChange > 0) {
                        changeClass = 'change-pos';  // 红色表示增加
                    } else if (numChange < 0) {
                        changeClass = 'change-neg';  // 绿色表示降低
                    }
                    changeText = `${stock.change}%`;
                }
            }

            html += `<tr>
                <td>${stock.code || '-'}</td>
                <td>${stock.name}</td>
                <td>${stock.ratio || '-'}</td>
                <td class="${changeClass}">${changeText}</td>
            </tr>`;
        }
    });

    html += `</tbody></table></div></div>`;
    return html;
}

// 组件：债券持仓
function renderBondHoldings(detail) {
    if (!detail.top_bonds || !Array.isArray(detail.top_bonds) || detail.top_bonds.length === 0) return '';

    // 提取并格式化季度信息（取第一个有季度信息的债券）
    const quarter = detail.top_bonds.find(b => b && b.quarter)?.quarter || '';
    const quarterText = quarter ? `（${formatQuarter(quarter)}）` : '';

    let html = `<div class="fund-detail-section">
        <div class="fund-detail-section-title">重仓债券${quarterText}</div>
        <div class="fund-detail-table-wrapper"><table class="fund-detail-table">
            <thead><tr><th>债券代码</th><th>债券名称</th><th>占净值比例</th></tr></thead>
            <tbody>`;

    detail.top_bonds.forEach(bond => {
        if (bond && bond.name) {
            html += `<tr>
                <td>${bond.code || '-'}</td>
                <td>${bond.name}</td>
                <td>${bond.ratio || '-'}</td>
            </tr>`;
        }
    });

    html += `</tbody></table></div></div>`;
    return html;
}

// 主渲染函数：组合所有组件
function renderFundDetail(code, detail) {
    const detailCard = document.getElementById(`detail-${code}`);
    if (!detailCard) return;

    // 检查是否有错误
    if (detail.error) {
        detailCard.innerHTML = `
            <div style="text-align: center; color: var(--fund-pos);">
                <div>${detail.error}</div>
                <div style="font-size: 0.8rem; margin-top: 0.5rem;">请稍后重试</div>
            </div>
        `;
        return;
    }

    // 确保 detail 是对象
    if (!detail || typeof detail !== 'object') {
        detailCard.innerHTML = `
            <div style="text-align: center; color: var(--fund-pos);">
                <div>数据格式错误</div>
            </div>
        `;
        return;
    }

    // 添加收起按钮
    let html = `
        <div class="fund-detail-collapse-btn" onclick="toggleFundDetail('${code}')">
            <span>▲ 收起</span>
        </div>
    `;

    // 组合所有组件
    html += renderBasicInfo(detail);
    html += renderFeeInfo(detail);
    html += renderBenchmark(detail);
    html += renderNavTrendsSection(code, detail);
    html += renderStockHoldings(detail);
    html += renderBondHoldings(detail);

    detailCard.innerHTML = html;
}

// 确保 toggleFundDetail 在全局作用域可用
window.toggleFundDetail = toggleFundDetail;

// ==================== 自动刷新 ====================
function startAutoRefresh() {
    // 清除所有定时器
    if (refreshTimer) {
        clearInterval(refreshTimer);
        refreshTimer = null;
    }
    if (statusCheckTimer) {
        clearInterval(statusCheckTimer);
        statusCheckTimer = null;
    }

    // 启动状态检查定时器（每分钟检查一次交易状态）
    statusCheckTimer = setInterval(async () => {
        await updateStatus();
        await checkAndToggleRefresh();
    }, REFRESH_INTERVAL);

    // 立即检查一次是否需要刷新
    checkAndToggleRefresh();
}

// 根据交易状态启动或停止数据刷新
async function checkAndToggleRefresh() {
    const isTrading = statusData?.is_trading;

    if (isTrading) {
        // 交易时段：启动数据刷新定时器
        if (!refreshTimer) {
            refreshTimer = setInterval(async () => {
                await loadQuote(true);  // force=true 确保获取最新行情
            }, REFRESH_INTERVAL);
        }
    } else {
        // 非交易时段：停止数据刷新定时器
        if (refreshTimer) {
            clearInterval(refreshTimer);
            refreshTimer = null;
        }
    }
}

// ==================== 标签页切换 ====================
document.querySelectorAll('.tab').forEach(tab => {
    tab.addEventListener('click', function() {
        // 移除所有 active
        document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
        document.querySelectorAll('.tab-content').forEach(c => c.classList.remove('active'));

        // 添加 active
        this.classList.add('active');
        const tabName = this.dataset.tab;
        document.getElementById(`tab-${tabName}`).classList.add('active');

        // 切换到持有时刷新数据
        if (tabName === 'holdings') {
            loadQuote();
        }
    });
});

// ==================== 初始化 ====================
async function init() {
    await updateStatus();
    await loadFunds();
    await loadQuote();
    startAutoRefresh();
}

init();
