# 社区科学馆电话导览

策展员录入展项讲词、校样并发布数字菜单。线路播放实际提示后，来访者按键选听展项。值班员可以在通话中请求切换菜单，挂断后核对按实播排列的固定复盘。音段用合成标识表示，持久实播账是模拟线路的出声记录。

## 运行

需要 Python 3.11 标准库。以下命令从项目根目录执行。

```sh
python3 -B -m calls.http_service --db ./gallery.sqlite --port 8080
python3 -B check_project.py
python3 -B -m tests.support
```

回归入口 `check_project.py` 由运行平台提供。独立使用源码时可以执行 `python3 -B -m unittest discover -s tests -t . -v`。演示自行创建临时馆库，经环回 HTTP 采集、扣留并补送线路回报，办理实播和复盘，最后重开原库复领。服务只监听 `127.0.0.1`。保留馆库文件及同目录的 `gallery.sqlite.line` 以恢复设备端与导览端的原记录。首次启动空馆库时装入甲、乙样例。已有用户目录时记录跳过样例。之后启动保留修改过的草案、讲词、现行版和通话。

## JSON HTTP 接口

GET 在查询串中提供 `action` 和相应参数。POST 以 JSON 对象提供 `action` 和相应字段。成功响应为 JSON，普通办理返回 200，实播确认尚未送到调度时返回 202。字段错误、非法数字、校样重复码及缺稿返回 400。未知通话、冻结菜单、已发布版、事件、选段或封件返回 404。原号异参、已结束通话的新现场动作、逆行设备时钟或挂断前封存返回 409。错误响应的 `error` 字段为可读原因。操作者提供的馆藏、通话、请求和新键音编号由 1 至 80 个 ASCII 字母、数字、下划线或连字符组成。事件、轮次、选段及复盘的复领参数可使用相应派生原号。

| 接口 | GET action 与参数 | POST action 与字段 |
| --- | --- | --- |
| `/menus` | `revision(exhibit_id, revision_id)`、`draft(draft_id)`、`preview(draft_id)`、`frozen(menu_id)`、`current(menu_key)` | `revision(exhibit_id, revision_id, text, audio_id)`、`draft(draft_id, rows)`、`publish(menu_id, menu_key, draft_id)` |
| `/call` | `snapshot(call_id)`、`pending-prompts(call_id)` | `open(call_id, request_id, menu_id)`、`switch(call_id, request_id, menu_id)`、`hangup(call_id, request_id[, tick])` |
| `/events` | `prompt(call_id, request_id)`、`deadlines(call_id)` | `prompt(call_id, request_id, event_id, tick)`、`digit(call_id, event_id, tick, digit)`、`deadline(call_id, digit_event_id, tick)`、`receive(call_id, event_id)` |
| `/selection` | `status(call_id)`、`original(call_id, selection_id)` | `drain(call_id)`、`play-one(call_id[, confirm])` |
| `/review` | `original(review_id)`、`for-call(call_id)` | `seal(call_id)` |

草案 `rows` 是对象数组，每行含 `code`、`exhibit_id` 和 `revision_id`。`code` 是非空 ASCII 数字串。原始行可暂存错误，校样和发布时才以完整草案校验。校样逐码列出短长码关系及音段。发布把码表、讲词全文、讲词修订及提示一起冻结，更新指定 `menu_key` 的现行指向。样例键 `alpha` 的现行版为 `alpha-v1`，键 `beta` 的现行版为 `beta-v1`。甲的 `1` 选择甲短，`12` 选择甲长，`03` 选择透镜。乙的 `2` 选择乙项。

接入和切换提出具体冻结菜单的播放请求。线路报告实际首响时，才以 `round:<request_id>` 建立轮次。`pending-prompts` 列出仍可兑现的请求。首响、采键和届期提交给设备端后有稳定原事件号。设备端可继续采集，即使早前某条回报尚未送达。`receive` 模拟线路往导览端转交一个已采动作，可按任意顺序调用，重复交接复领原动作。导览逐步确认现场前段，缺口后的选段待核。`caught_up` 表示已知范围内无待核或待播。挂断固定末端范围，结束前的动作仍可补报。

`tick` 为非负整数拍。每次采键独立安排 3 拍后的合成届期，届期号为 `deadline:<digit_event_id>`。`deadline` 在登记的届期拍提交。同拍以设备提交的先后为准。设备时钟跨过某拍时会先记入该拍未采的届期，届期仍由 `receive` 转交。挂断可带现场拍，省略时在设备当前拍办理。`deadlines` 列出届期号、预定拍及是否已采。续键推进同一次输入，完整且不可延长的码立即成选。可延长的输入保留最近一次完整码，只有当前等待的届期能兑现。无匹配键串清空。新首响结束旧轮仍未成选的输入。旧轮已成选的项目保留其顺序和出处。

每个键音或届期的候选选段号为 `selection:<event_id>`。原号状态可以是 `pending`、`no_selection`、`ready` 或 `played`。已经采集但尚未交接的动作在导览端尚无选段记录。`status` 同时列出缺口、队列长度和实际出声。收到回报会安排已经确认可播放的选段。模拟播放台通过 `drain` 兑现队列，通过 `play-one` 兑现队首。演练实播已完成但确认失答时，可以调用 `play-one` 并传 `confirm: false`，再重开原库并续办队首。待核或者待确认时，挂断后的 `seal` 返回 `pending` 且 `review_id` 为空。查清后返回 `review:<call_id>`，各条目保留实播序号、选段原号、原轮、菜单、键码、展项、讲词修订和音段。
