# 回收站配置与统计口径

启用配置放在 `base_state.recycle_station`：

```json
{"level": 3}
```

`level` 为0表示未建造，1至3表示当前等级。省略配置沿用旧版设施范围。等级不可降级，独立舱室不耗电，进驻容量依次为1、2、2人。

100%效率每48小时完成一次转化，三级额外+20%，每位有效进驻干员+1%，技能同槽升级覆盖后再叠加。默认免费转化；未完成进度跨日保留。件数以长期稳态吞吐表示，具体材料种类、产物池轮换及保底计数分布尚未模拟。报告逐节点收取，单日最大产量低于仓库容量。

三级可按操作节点显式投入材料：

```json
{
  "level": 3,
  "material_value_lmd": 500,
  "input_values_lmd": {"30013": 100},
  "boost_inputs": {"segment_3": {"30013": 6}}
}
```

材料用游戏物品ID指定；此例每次第三节点投入6份固源岩组，共12小时的+50%转化提效。逐节点模拟剩余提效时长，求循环起点；持续的重复日投入总时长须不超过24小时。材料消耗单独列账。`material_value_lmd` 为平均产出机会价值；提供该估值时，也须提供每种投入材料的 `input_values_lmd`。其差额只影响经济评价，账号龙门币净变化独立计算。

省略估值时保留其他产出再补强回收站。省略投入时免费运转。MAA排班导出 `rooms.recycle` 的人员安排，材料投入操作在报告中说明。无人机目标不包含回收站。

来源：[PRTS回收站](https://prts.wiki/w/罗德岛基建/回收站)、[固定国服数据](https://github.com/Kengxxiao/ArknightsGameData/blob/bffe31bf66739842f99b457327066c695e2af389/zh_CN/gamedata/excel/building_data.json)、[MAA协议](https://docs.maa.plus/zh-cn/protocol/base-scheduling-schema.html)。
