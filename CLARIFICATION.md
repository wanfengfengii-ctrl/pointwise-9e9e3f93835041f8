# 电话导览的按键澄清

现有菜单、拍位、原事件转交及播放接口见 README.md。以下格式供新增的双候选通话使用。线路和出声仍用项目的合成事件。

## 采录与交接

`POST /events` 增加 `ambiguous-digit`，请求携带 `call_id`、`event_id`、`tick` 和 `candidates`。`candidates` 为由两个不同的 ASCII 数字字符组成的 JSON 数组，如 `["1", "2"]`。返回普通线路事件形状，`kind` 为 `ambiguous-digit`，`data.candidates` 保留两值。沿 `receive` 按原 `event_id` 交接。该次采键按普通键规则登记一笔届期，可用原 `deadline` 记录或用 `deadlines` 查询。沿用采键原号复领及异参冲突规则。

每通电话可首次登记一次双候选键。通话已经受理换菜单请求时，首次双候选登记返回 409。双候选已经采录时，首次换菜单请求也返回 409，包括双候选报告尚未交回的情形。后续普通键正常采录和转交。缺口以原现场顺位为准，仍可先办缺口前已确定的选段。

## 提问与确认

`POST /selection` 的 `offer` 携带 `call_id`、双候选 `event_id` 和 `request_id`。该键尚未进入已核前段或现时无可展示的问题时，返回 `{"status":"pending"}`。成功返回 `status: "offered"`、`mode`、`question_id` 和 `options`。每个问题有两个不同的 `option_id`。在同一通话内，按成功的提问请求原号和原参可复领当时的完整问题，后报抵达后也能查回原件。

- `mode: "digit"` 的选项含 `option_id` 和 `digit`，展示访客可能按下的原键。后报可继续补足选定原键的解释。
- `mode: "list"` 的选项含 `option_id` 和 `selections`，展示当前已核前段在对应解释下的有序成选。每条含 `selection_id`、`code`、`round_id`、`menu_id`、`exhibit_id`、`revision_id` 和 `audio_id`。清单包含已放行的共同项，`[]` 表示该侧当前无成选。两条清单有分歧时应可提问。首次作答时，只要两条清单之一已变，旧问题就返回 409，访客可用新提问号领取当前问题。

全服务采用上述一种 `mode`。`POST /selection` 的 `answer` 携带 `call_id`、`question_id`、`option_id` 和 `request_id`。只受理本通话问题中的选项，每次双候选采键只受理一份首次答复。成功返回固定回执，含 `status: "accepted"`、`call_id`、`question_id`、`option_id` 和 `request_id`。成功提问和回答均按原请求号同参复领，异参返回 409。有效答复一经受理，后续按所选解释续听。问答依据导览端已核前段，未交回的线路记录没有成选资格。

答复前的正式选段限两种解释的共同成选前缀。原号、码或冻结出处有差异就到达前缀边界。两个相同音段也会有各自的选段原号，分歧以后恰好相同的选段仍须等候。已有 `drain`、`play-one` 兑现正式选段。挂断后可复领既有答复，也可补齐截至挂断的回报，首次回答返回 409。齐报后仍未得到授权的分歧不出声。原场册按实际出声封存，空册也可签发。

## 样例

夹具用原馆藏讲词发布 `clarification-v1`，其中 `1` 等待届期或续键，`12`、`2`、`03` 可在末键成选。第 1 拍采 `u=["1","2"]`，第 2 拍采 `v="2"`，暂扣 v 的报告。只交回 u 时，原键 1 尚无成选，原键 2 已有 `selection:u`。补交 v 后，原键 1 可选 `selection:v` 的 12，原键 2 可先选 u 的 2，再选 v 的 2。在未回答时，两侧都没有可先行出声的选段。访客此时答早先的问题，按原键选 1 可听 12，按清单选早先的空项须先收到 409，再领取新问题。对照先交 v 后交 u、共同项落在争议前后、缺报挂断及同拍届期和后键的情况，可用 `python3 -B -m tests.clarification_scenarios feature` 核对。

`python3 -B -m tests.clarification_scenarios baseline` 用同一菜单走普通采键、实播、挂断和重开查册，可在原服务上运行。原 `.pointwise-runtime.json` 的核验与演示仍从项目根目录执行。
