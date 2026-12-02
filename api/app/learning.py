"""HSK helpers (normalize level, optional pinyin/highlight utilities).

Separate from LLM / TTS. Product UI uses level only; pinyin/highlight
are unused after chat removal but kept as library helpers.
Heuristic A: highlight CJK words not in the learner's known HSK band
(words above current level, or unknown to the small embedded lists).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

Level = Literal["hsk1", "hsk2", "hsk3"]
ALLOWED_LEVELS: tuple[Level, ...] = ("hsk1", "hsk2", "hsk3")

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")

# Compact embedded lists (not full HSK). Level numbers: 1 / 2 / 3.
_HSK1 = """
我 你 他 她 们 的 了 吗 呢 吧 不 没 很 也 都 和 在 是 有 要 会 能 想 喜欢
去 来 回 到 给 对 从 比 这 那 哪 谁 什么 怎么 为什么 几 多 少 大 小 好 坏
上 下 里 外 前 后 左 右 中 东 西 南 北 今天 明天 昨天 现在 时候 年 月 日
点 分 上午 下午 晚上 早上 天 天气 冷 热 吃 喝 看 听 说 读 写 学 做 买 卖
开 关 走 跑 坐 站 睡 叫 请 问 谢 对不起 没关系 再见 你好 老师 同学 朋友
家人 爸爸 妈妈 哥哥 姐姐 弟弟 妹妹 男 女 人 名字 中国 北京 上海 家 学校
商店 医院 饭馆 火车站 飞机 车 书 水 茶 咖啡 米饭 面条 菜 水果 苹果 钱
块 元 号 岁 个 本 杯 件 些 一 二 三 四 五 六 七 八 九 十 百 千 万 零
两 半 工作 学习 生活 时间 地方 东西 问题 意思 汉语 中文 英语 电影 音乐
高兴 忙 累 饿 渴 对 错 新 旧 快 慢 远 近 高 低 长 短 白 黑 红 蓝 绿
真 太 最 更 还 再 就 才 先 已经 正在 可以 应该 必须 觉得 知道 认识 明白
开始 结束 帮助 练习 休息 玩 旅行 运动 天气 很好
"""

_HSK2 = """
但是 因为 所以 虽然 可是 如果 还是 或者 然后 其实 当然 比如 感觉 希望
准备 决定 同意 了解 介绍 回答 参加 比赛 运动 健康 身体 医院 药 休息
房间 厨房 卫生间 公司 办公室 会议 同事 经理 客户 服务 便宜 贵 漂亮
漂亮 舒服 安静 干净 脏 麻烦 简单 复杂 容易 难 重要 特别 一般 一样
一样 不同 别的 自己 别人 大家 每 各 次 遍 下 刚才 以前 以后 最近
将来 过去 今年 明年 去年 星期 周末 节日 生日 结婚 离 结婚 孩子 妻子
丈夫 男朋友 女朋友 邻居 客人 礼物 衣服 裤子 鞋子 颜色 黑色 白色
红色 天气 阴 晴 刮风 下雨 雪 温度 春天 夏天 秋天 冬天 公共汽车 地铁
出租车 自行车 走路 左右 旁边 对面 中间 附近 远 近 公里 米 路 街
桥 河 山 公园 博物馆 电影院 银行 邮局 超市 市场 票 护照 签证
旅游 宾馆 饭店 菜单 味道 甜 咸 辣 酸 苦 牛奶 面包 鸡蛋 鱼 肉 鸡
蔬菜 西瓜 香蕉 葡萄 果汁 啤酒 白酒 抽烟 酒 眼睛 耳朵 鼻子 嘴巴
手 脚 头 头发 脸 心 病 发烧 感冒 疼 药 检查 公斤 斤 号 楼 层
房间 门 窗 桌子 椅子 床 灯 电脑 手机 电视 报纸 杂志 照片 信
电子邮件 网站 新闻 故事 文化 历史 艺术 画 歌 舞 足球 篮球 游泳
跑步 打球 踢 滑雪 爱好 兴趣 习惯 计划 目标 机会 经验 经验 成绩
考试 作业 课本 词典 语法 汉字 句子 课文 对话 发音 口音 流利
水平 进步 错误 改正 注意 小心 危险 安全 安静 热闹 方便 麻烦
免费 贵 便宜 打折 钱 现金 信用卡 银行卡 工资 价格 元 毛 分
"""

_HSK3 = """
经验 机会 环境 满意 影响 关系 发展 提高 解决 完成 发生 出现
表示 说明 证明 认为 相信 怀疑 担心 害怕 兴奋 紧张 放松 失望
成功 失败 困难 挑战 压力 情绪 性格 态度 观点 意见 建议 批评
表扬 鼓励 支持 反对 同意 拒绝 选择 决定 安排 组织 管理 负责
要求 条件 标准 质量 数量 速度 程度 方法 方式 过程 结果 原因
目的 意义 作用 功能 技术 科学 研究 教育 文化 传统 现代 社会
经济 政治 法律 权利 义务 自由 平等 公平 安全 危险 保护 破坏
污染 环境 自然 动物 植物 气候 季节 温度 湿度 空气 阳光 风景
城市 乡村 建筑 交通 通讯 网络 信息 媒体 广告 新闻 报道 采访
表演 观众 演员 导演 作家 记者 艺术家 科学家 工程师 医生 护士
警察 司机 服务员 老板 员工 顾客 病人 学生 教授 校长 班长
宿舍 教室 图书馆 实验室 操场 健身房 游泳池 球场 舞台 剧院
博物馆 展览 会议 活动 节日 庆祝 礼物 派对 婚礼 葬礼 旅行
护照 签证 海关 机场 航班 火车 汽车 轮船 地铁 公交 出租
酒店 旅馆 民宿 房间 预订 取消 延迟 准时 迟到 早退 请假
加班 出差 开会 报告 文件 邮件 合同 项目 预算 利润 损失
市场 公司 工厂 商店 超市 银行 邮局 医院 药店 诊所 学校
幼儿园 小学 中学 大学 专业 课程 考试 毕业 学位 证书 简历
面试 工作 职业 事业 梦想 理想 目标 计划 安排 日程 日历
钟表 手表 闹钟 时间 小时 分钟 秒钟 早上 中午 下午 晚上
半夜 凌晨 周末 假期 假期 暑假 寒假 春节 中秋 国庆 元旦
生日 纪念日 约会 见面 分别 离开 回来 搬家 搬家 出国 回国
留学 移民 旅游 观光 景点 导游 地图 指南 介绍 推荐 评价
评论 点赞 分享 下载 上传 删除 保存 打印 复印 扫描 发送
接收 回复 转发 抄送 附件 密码 账号 用户 会员 客户 服务
产品 商品 货物 订单 快递 包装 退货 换货 发票 收据 折扣
优惠 促销 广告 品牌 质量 价格 便宜 贵 划算 浪费 节省
消费 收入 支出 存款 贷款 利息 股票 投资 保险 税收 工资
奖金 小费 房租 水电 煤气 网费 话费 交通费 生活费 学费
"""


def _words(blob: str) -> set[str]:
    return {w for w in blob.split() if w}


_LEVEL_WORDS: dict[int, set[str]] = {
    1: _words(_HSK1),
    2: _words(_HSK2),
    3: _words(_HSK3),
}

# word -> minimum HSK band (1–3)
_WORD_BAND: dict[str, int] = {}
for band in (1, 2, 3):
    for w in _LEVEL_WORDS[band]:
        _WORD_BAND.setdefault(w, band)

_MAX_WORD_LEN = max((len(w) for w in _WORD_BAND), default=4)


def normalize_level(raw: str | None) -> Level:
    value = (raw or "hsk1").strip().lower()
    if value in ALLOWED_LEVELS:
        return value  # type: ignore[return-value]
    # Accept "HSK1" / "1" style loosely
    compact = value.replace(" ", "").replace("-", "")
    for lvl in ALLOWED_LEVELS:
        if compact == lvl or compact == lvl.replace("hsk", ""):
            return lvl
    return "hsk1"


def level_number(level: str) -> int:
    lvl = normalize_level(level)
    return int(lvl.replace("hsk", ""))


def known_words_for_level(level: str) -> set[str]:
    n = level_number(level)
    known: set[str] = set()
    for band in range(1, n + 1):
        known |= _LEVEL_WORDS.get(band, set())
    return known


@dataclass(frozen=True)
class TextSegment:
    text: str
    pinyin: str | None
    highlight: bool


def _is_cjk(ch: str) -> bool:
    return bool(_CJK_RE.fullmatch(ch))


def _segment_hanzi(text: str) -> list[str]:
    """Greedy longest-match against embedded vocab; else single CJK / non-CJK runs."""
    parts: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if not _is_cjk(ch):
            j = i + 1
            while j < n and not _is_cjk(text[j]):
                j += 1
            parts.append(text[i:j])
            i = j
            continue
        matched = False
        upper = min(_MAX_WORD_LEN, n - i)
        for length in range(upper, 0, -1):
            candidate = text[i : i + length]
            if length == 1 or candidate in _WORD_BAND:
                parts.append(candidate)
                i += length
                matched = True
                break
        if not matched:
            parts.append(ch)
            i += 1
    return parts


def _pinyin_for(text: str) -> str | None:
    if not text or not any(_is_cjk(c) for c in text):
        return None
    from pypinyin import Style, lazy_pinyin

    syllables = lazy_pinyin(text, style=Style.TONE, errors=lambda x: [])
    joined = " ".join(s for s in syllables if s)
    return joined or None


def pinyin_line(text: str) -> str | None:
    """Full-line pinyin with tone marks."""
    return _pinyin_for(text)


def _should_highlight(token: str, known: set[str]) -> bool:
    if not any(_is_cjk(c) for c in token):
        return False
    if token in known:
        return False
    band = _WORD_BAND.get(token)
    if band is not None:
        return True  # in vocab but above learner level
    # Unknown CJK (not in small lists): treat as new / above-level.
    return True


def annotate(text: str, level: str) -> tuple[str | None, list[TextSegment]]:
    """Return (full_pinyin, segments). Raises on unexpected errors — caller catches."""
    known = known_words_for_level(level)
    tokens = _segment_hanzi(text)
    segments: list[TextSegment] = []
    pinyin_parts: list[str] = []
    for token in tokens:
        py = _pinyin_for(token)
        if py:
            pinyin_parts.append(py)
        segments.append(
            TextSegment(
                text=token,
                pinyin=py,
                highlight=_should_highlight(token, known),
            )
        )
    full = " ".join(pinyin_parts) if pinyin_parts else None
    return full, segments


def safe_annotate(
    text: str, level: str
) -> tuple[str | None, list[dict[str, object]] | None]:
    """Best-effort annotate; on failure return (None, None)."""
    try:
        pinyin, segments = annotate(text, level)
        return pinyin, [
            {"text": s.text, "pinyin": s.pinyin, "highlight": s.highlight}
            for s in segments
        ]
    except Exception:
        return None, None
