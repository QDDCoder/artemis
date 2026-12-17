"""Artemis pro 吃满 goal 模板（含逛街/弹窗/错 App/强杀约束）。"""

from __future__ import annotations

BROWSE_RULES = (
    "【逛街/浏览/订阅/阅读类硬性规则】必须用上滑/点商品或文章详情等真实浏览推进进度，"
    "禁止靠长时间空等页面倒计时。禁止连续2次以上动作全是 wait_for_delay；"
    "单次 wait_for_delay 不得超过15秒，且不得连续超过1次。"
    "每至少2个操作步骤须含一次滑动或点击。"
    "若进度条或倒计时数字连续2次截图无变化，或单个子任务已执行超过8分钟仍无法完成，"
    "则在 task_plan 标 [!] 并立即返回任务中心领取已有奖励，继续下一项。"
    "禁止在 task_plan 里只写「等待90秒倒计时结束」而不做滑动点击。"
)

SCREEN_RULES = (
    "【屏幕与亮度硬性规则】全程在亮屏状态下操作（可把系统亮度调到最低约8以省电，"
    "但禁止在息屏/黑屏/锁屏下点击、滑动或 wait_for_delay 计时长）。"
    "若截图显示息屏、锁屏或界面不可见：先唤醒并解锁，确认页面可见后再继续；"
    "禁止在 Asleep 状态空想等倒计时或声称在看视频/广告。"
)

ANTI_STALL_RULES = (
    "【防呆等/防死循环硬性规则】禁止用连续 wait_for_delay 刷倒计时或停在同一页傻等。"
    "单次 wait_for_delay 不得超过15秒；任意两次 wait_for_delay 之间必须至少有一次 swipe 或 click，"
    "并对比新截图看倒计时数字、领取按钮、进度条是否发生变化。"
    "若「轻滑/点返回/点任务项」后界面仍与上次相同，禁止再 wait：在 task_plan 标 [!]，"
    "回金币中心改做激励广告/逛街/开宝箱等可领项，或 force-stop 换入口。"
    "开宝箱/冷却读秒若剩余超过90秒：不得驻留死等，须离开该页做其他高价值任务，"
    "本会话对同一宝箱冷却最多回来抽查2次。"
    "若最近4步几乎没有界面变化（同页同倒计时、同按钮文案），视为死循环，"
    "必须执行类人重试的 A 或 B，不得继续重复同类操作。"
)

HUMAN_RETRY_RULES = (
    "【类人重试/止损硬性规则】像真人：同一按钮、同一入口、同一返回键、同一坐标"
    "最多尝试2次；若第2次后页面仍无明显变化、像素校验仍失败、或仍进不了任务中心/金币中心，"
    "禁止第3次重复点击。必须立刻在 task_plan 标 [!] 并二选一："
    "(A) 对目标App force-stop 后冷启动，改走其他入口（底部「赚钱」/「福利」/首页金币悬浮等）；"
    "(B) 跳过该子项，直接做下一优先级任务（签到/领取/广告/逛街/档位）。"
    "禁止「赚钱Tab↔返回箭头」等无进展往返超过1轮（来回合计不超过4次点击）。"
    "进入金币中心若已用超过6步仍不见任务列表，必须执行 A 或 B，不得继续盲点。"
)

VIDEO_TIER_RULES = (
    "【看视频档位/计时长硬性规则】只认目标App任务体系内的计时条/档位进度与「领取」按钮；"
    "禁止把满屏其它App下载广告(如天天快讯/红果短剧等站外拉活)当成可完成档位死磕。"
    "进入「看视频赚钱/最高X万/新人看视频」后：若连续2次截图金币余额与档位进度均无变化，"
    "或同一子项已超12步仍无「领取成功/已完成」，或超过8分钟：必须在 task_plan 标 [!]，"
    "立即返回金币中心，改做激励广告/逛街/开宝箱；禁止反复点播放/暂停/同区域盲点磨步数。"
    "同一看视频子项最多2种不同操作路径(如点播放、上滑换条各1次)，无效则跳过，不得第3种重试。"
    "若误入站外App或前台包名非目标包超过5步，按错App规则 Home 冷启动目标App后跳过该档位。"
)

DIALOG_RULES = (
    "【宝箱/奖励弹窗硬性规则】出现「获得开宝箱奖励/获得开箱奖励/恭喜获得」等遮罩弹窗时，"
    "必须先点击弹窗内的「开心收下」「立即收下」「我知道了」「知道了」等关闭或领取按钮；"
    "禁止在弹窗仍遮挡界面时点击被遮住的「开宝箱得金币」「开宝箱」入口。"
    "若开宝箱流程连续2次因弹窗遮挡或像素校验失败，在 task_plan 标 [!]，"
    "先关掉所有弹窗回到金币中心任务列表，改做签到/激励广告/看视频档位等其他高价值项，"
    "勿在同一坐标重复盲点超过2次；本会话完整开宝箱领取循环不超过6轮。"
)


def app_context_rules(pkg: str, label: str) -> str:
    return (
        f"【目标App与恢复硬性规则】本会话仅服务 {label}，包名 {pkg}。"
        "若当前前台不是该包名：禁止在其他App内清弹窗/领奖励/看直播超过5步；"
        "须在3步内按手机 Home 键回到系统桌面（启动器），再从系统桌面冷启动本目标App。"
        "若陷入死循环、或触犯「类人重试」规则：对目标App force-stop 后重新打开；"
        "本会话对该App的强杀重启不超过3次。"
    )


SESSION_MORNING_LIMIT = (
    "【会话时长·晨间】自冷启动目标App起本 Artemis 会话最长不超过60分钟；"
    "到点必须在 task_plan 标 [!] 并回桌面出报告；优先完成签到+直接领取+激励广告(≤4条)，"
    "禁止拖延逛街/长看视频档位。"
)

SESSION_EVENING_LIMIT = (
    "【会话时长·晚间】自冷启动目标App起本 Artemis 会话最长不超过60分钟；"
    "到点必须在 task_plan 标 [!] 并回桌面出报告，未完成项列入报告即可。"
)

SESSION_DAYTIME_PULSE_LIMIT = (
    "【会话时长·白天脉冲】自接棒或进入目标App起最长不超过12分钟；到点必须停在 App 内推荐首页（推荐视频流）且目标包名仍前台，"
    "禁止按 Home 回到系统桌面（刷流脚本续刷需要 App 内推荐页，不是手机桌面）。不得无限刷任务短视频。"
)

MORNING_PRIORITY = (
    "【晨间优先顺序】仅做：1)签到 2)直接领取/宝箱/开心收下/开宝箱(短冷却可跳过) "
    "3)激励广告(本会话最多4条)。禁止逛街超过1项、禁止赚钱向长看视频档位、"
    "禁止站外广告H5死磕。"
)

TASK_WHITELIST_RULES = (
    "【任务点击白名单·禁止乱点】在金币中心/任务列表：只点与当前 task_plan 优先级匹配的条目，"
    "且标题/按钮须在白名单内；其余一律上滑跳过，禁止「见红点就点」。"
    "白名单：签到；「领取/待领取/开心收下/立即领取」且不需下载安装；"
    "本 App 内「看广告得金币/激励视频/看视频领」类（站外「进入页面点三次」类最多尝试2条，"
    "第2条仍进站外或要登录则本会话不再点该类）；"
    "「逛街/逛一逛/浏览商品/阅读」类（逛街须遵守浏览规则）；"
    "任务体系内「看视频赚钱/新人看视频/看文章或视频」档位（遵守看视频档位规则）。"
    "黑名单（禁止点）：下载/安装/打开应用/试玩/游戏中心/应用商店/商品下单/话费充值/"
    "拼多多京东引流页/直播打赏/分享助力/邀好友/关注公众号/绑卡提现/问卷/短剧拉活下载；"
    "列表里看不清用途的悬浮红包、『更多赚钱』随机活动先不点。"
    "每次点击前在 task_plan 写明点的任务标题；误入黑名单页立即返回并标[!]跳过。"
)

PULSE_PATROL_HANDOFF_RULES = (
    "【巡检交棒·当前画面优先】刷流脚本已在目标App内主动停下，当前截图极可能仍显示"
    "开宝箱浮层、收益弹窗或金币/任务页。禁止第一步就 force-stop 或回桌面冷启动（会丢失宝箱入口）。"
    "先根据当前可见界面处理：开宝箱→开心收下/我知道了→待领取点掉。"
    "仅当截图证明前台不是目标包名、黑屏锁屏、或当页无任何可点宝箱/领取时，才允许按 Home 回系统桌面后冷启动并进金币中心。"
)

DAYTIME_PULSE_BODY = (
    "进入任务中心/金币中心或接棒当前画面。优先：可开宝箱（含开宝箱后任务体系内短视频，"
    "须看完当前轮并领取）、直接领取/开心收下、激励广告（本会话最多3条）。"
    "凡页面要求在任务体系内上滑看短视频才能领的，由你在本脉冲内做完并领取，不要半道停手。"
    f"{SESSION_DAYTIME_PULSE_LIMIT}{TASK_WHITELIST_RULES}"
    f"{SCREEN_RULES}{ANTI_STALL_RULES}{HUMAN_RETRY_RULES}{DIALOG_RULES}{VIDEO_TIER_RULES}"
    "完成后回到 App 内推荐首页（底栏「首页」+ 上滑2次确认推荐流）并停在该 App 前台；不要按 Home 回系统桌面——刷流脚本将马上续刷。"
    "中文报告本脉冲做了什么、起止金币。"
)


def _eat_full_goal_body() -> str:
    return (
        "凡「去看视频/看视频赚钱/看文章或视频/新人看视频/看视频领」等计时长或分档入口，"
        "必须在任务体系内看完并回到任务页领取所有可领奖励（含额外档/待领取），"
        "不得当成普通首页推荐流刷。"
        "优先：1)签到 2)直接领取/宝箱/红包/开心收下/开宝箱 "
        "3)激励广告（看广告得金币等，完整看完并领取，本会话最多8条；广告内观看也由你完成） "
        "4)逛街/浏览类（须遵守浏览规则） 5)赚钱向看视频/看内容档位推进并领取。"
        f"{SCREEN_RULES}{ANTI_STALL_RULES}{HUMAN_RETRY_RULES}{BROWSE_RULES}"
        f"{VIDEO_TIER_RULES}{DIALOG_RULES}"
        "直到今日上限/次数用完，或连续上滑2次无新入口（整页最多上滑6次）。"
        "子页完成后回任务中心继续。"
        "不要点下载/安装/打开应用/商品下单/提现，不要输入信息；"
        "遇验证码、滑块或账号异常立即停下。"
        "完成后回桌面，中文报告各项完成量与页面金币现金。"
    )


def eat_full_goal(app_open: str, pkg: str, label: str) -> str:
    return evening_eat_full_goal(app_open, pkg, label)


def morning_sign_goal(app_open: str, pkg: str, label: str) -> str:
    return (
        f"{app_open}（包名 {pkg}），进入任务中心/金币中心，完成晨间签到与可快速领取项。"
        f"{app_context_rules(pkg, label)}"
        f"{SESSION_MORNING_LIMIT}{MORNING_PRIORITY}{TASK_WHITELIST_RULES}"
        f"{SCREEN_RULES}{ANTI_STALL_RULES}{HUMAN_RETRY_RULES}{DIALOG_RULES}"
        "做完签到与直接领取后，激励广告至多4条；然后回桌面中文报告金币现金。"
    )


def evening_eat_full_goal(app_open: str, pkg: str, label: str) -> str:
    return (
        f"{app_open}（包名 {pkg}），进入任务中心/金币中心/赚钱页，按优先级吃满今日高价值任务。"
        f"{app_context_rules(pkg, label)}"
        f"{SESSION_EVENING_LIMIT}{TASK_WHITELIST_RULES}"
        f"{_eat_full_goal_body()}"
    )


def daytime_pulse_goal(app_open: str, pkg: str, label: str, *, from_patrol: bool = False) -> str:
    open_line = (
        f"接棒处理 {label}（包名 {pkg}），当前应在 App 内："
        if from_patrol
        else f"{app_open}（包名 {pkg}）。白天巡检触发的高收益脉冲， narrowly："
    )
    handoff = PULSE_PATROL_HANDOFF_RULES if from_patrol else ""
    return f"{open_line}{handoff}{app_context_rules(pkg, label)}{DAYTIME_PULSE_BODY}"


def daytime_pulse_goal_for_app(app_key: str, *, from_patrol: bool = False) -> str:
    meta = {
        "douyin": ("打开抖音极速版", "com.ss.android.ugc.aweme.lite", "抖音极速版"),
        "baidu": ("打开百度极速版", "com.baidu.searchbox.lite", "百度极速版"),
        "toutiao": ("打开今日头条极速版", "com.ss.android.article.lite", "今日头条极速版"),
    }[app_key]
    return daytime_pulse_goal(*meta, from_patrol=from_patrol)


DAYTIME_PULSE_BY_APP = {
    "douyin": daytime_pulse_goal_for_app("douyin"),
    "baidu": daytime_pulse_goal_for_app("baidu"),
    "toutiao": daytime_pulse_goal_for_app("toutiao"),
}


MORNING_SIGN_BY_AUTOMATION_ID = {
    "auto_c4morn_b030134a": morning_sign_goal(
        "打开抖音极速版", "com.ss.android.ugc.aweme.lite", "抖音极速版"
    ),
    "auto_c4morn_6b670b95": morning_sign_goal(
        "打开百度极速版", "com.baidu.searchbox.lite", "百度极速版"
    ),
    "auto_c4morn_17d4aac8": morning_sign_goal(
        "打开今日头条极速版", "com.ss.android.article.lite", "今日头条极速版"
    ),
}

EVENING_EAT_FULL_BY_AUTOMATION_ID = {
    "auto_b030134a4b3c": evening_eat_full_goal(
        "打开抖音极速版", "com.ss.android.ugc.aweme.lite", "抖音极速版"
    ),
    "auto_6b670b95032e": evening_eat_full_goal(
        "打开百度极速版", "com.baidu.searchbox.lite", "百度极速版"
    ),
    "auto_17d4aac81f86": evening_eat_full_goal(
        "打开今日头条极速版", "com.ss.android.article.lite", "今日头条极速版"
    ),
}

# 兼容旧引用
EAT_FULL_BY_AUTOMATION_ID = EVENING_EAT_FULL_BY_AUTOMATION_ID

SEGMENT_PURE_FEED_FALLBACK = (
    "打开{app_label}，回到 App 内推荐首页（推荐视频流），仅机械上滑几次确认能正常刷视频；"
    "亮屏操作（可最低亮度），禁止息屏下刷视频；"
    "禁止进入任务中心/金币中心/赚钱页，禁止签到/领广告/领档位/逛街任务，完成后回系统桌面。"
)