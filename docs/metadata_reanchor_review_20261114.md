# Metadata 恢复「内容重锚」REVIEW 疑点分析（2026-11-14 便携版运行）

> 分析对象：`D:\Video\LCTA-Portable-Full\metadata_recovery\run_20261114_231521`
> 游戏构建：`global-metadata.dat` 50,227,844 B（2026-11-12 11:04），IL2CPP v39
> 结论一句话：**疑点是真的（求解链确实错了 3420 字节），但兜底门已把它修正，产物内容正确；
> 真正的遗留问题只有「写回的头三元组是杂交体」与「求解器靠兜底门救场」两点。**

---

## 1. 疑点原文

`run-report.json` → `verdicts.solve = "REVIEW"`，`solve.review` 只有一条：

```
attributeData/attributeDataRange 内容重锚：range 物理 0x2EF5A94→0x2EF67F0（Δ=+3420）；
attributeData size 2237720→2241140（数组 maxStart=2241140）
```

其余阶段 `locate/extract/verify/rebuild` 全 PASS，重建产物 50,221,602 B。
按照页面文档的判读规则，REVIEW =「求解存在歧义项，需人工看一下」。

## 2. 结论速览

| 层面 | 判定 | 依据 |
| --- | --- | --- |
| 这条 REVIEW 是否是误报 | **不是误报**，是真实偏差（拼装链把 attributeData 取短 3420B） | 见 §3 内容证据 |
| 产物内容是否正确 | **正确**。7 个受 reanchor 影响的节全部落在真实位置 | 见 §3、§4 |
| 头部字段是否完全自洽 | **否**。`attributeData.count` 仍是诱饵三元组的 47878（应为 2241140） | 见 §5 |
| 求解器是否健壮 | **不健壮**。这次由兜底门救回；若偏差超限或扫描不命中会静默产出错文件 | 见 §6 |
| 需要返工重建吗 | **不需要**。仅 `standard-rebuilt.dat` 头里 4 字节的 count 字段值不是游戏真值 | 见 §5 |

## 3. 疑点是真的：两个候选位置的实测对比

拼装链（按头三元组 #63 的尺寸）给出 `attributeData` 结束于 `0x2EF5A94`；
内容扫描给出 `0x2EF67F0`（正好 +3420）。

| 检查项 | 链位置 `0x2EF5A94` | 扫描位置 `0x2EF67F0` |
| --- | --- | --- |
| 首条记录 | `{0x7373416b, 1818389861}` | `{0x02000002, 0}` |
| token 高字节合法率 | 24 / 20000 | **20000 / 20000** |
| startOffset 单调 | 否（full_mono=False） | **是（19999/19999）** |
| 首条 startOffset | 1818389861 | **0** |
| 末条 startOffset | 4103995394 | **2241140** |
| 记录数 × 8 | — | **95199 × 8 = 761592 = attributeDataRange.size** |
| 内容观感 | 属性 blob 正文：`"Service"` `"Unsafe"` `"Microsoft"` `"Mono.Cecil"` | 严格 `{token u32, startOffset u32}` 数组 |

链位置就是 `attributeData` 内部（后面还跟着约 3.4KB 的属性 blob 文本），
所以 **`attributeData` 真实大小是 2241140，头里 #63 三元组的 2237720 是错的**。
扫描位置不只"像"数组，还满足自定义属性的硬不变量：
**range 数组末条 startOffset == attributeData 字节大小**（`CppDumper` 用 `ranges[i+1]` 取 end，末条即哨兵）。

## 4. 下游 6 节（被 +3420 平移的部分）也证明平移是对的

`attributeDataRange` 之后的节整体 +3420，逐节内容自校验：

- `unresolvedVirtualCallParameterRanges`（10320 条 `{start,count}`）：start 单调，
  **全部 10320 条满足 `start+count ≤ 30756`（= unresolvedVirtualCallParameterTypes 记录数）**，
  末条 `(30754, 2)` 恰好收在 30756 ✔
- `unresolvedVirtualCallParameterTypes`：**修正后** max = 121077 < parameters(378502)；
  **修正前**（-3420 处）出现 `0x20000001`（越界 4000 倍）✘
- `exportedTypeDefinitions`：max 51647 < typeDefinitions(51653) ✔
- `stringLiteral` 的 dataIndex 最大 937964 **恰好等于** `stringLiteralData.size` ✔

## 5. 根因：求解器在"尾段间隙"里选错了头三元组

1. 加密头是 **67 个 (size,count,offset) 三元组**（804 B = 67×12），其中**只有 31 个是真的**，
   其余是诱饵（跨版本三元组数 63 / 87 / 103 / 67 变化，即靠"塞假三元组"混淆映射）。
2. 本版 `attributeData` 有两个候选：

   | 三元组 | size | count | size−count | 性质 |
   | --- | --- | --- | --- | --- |
   | **#45** | 2241140 | 2241140 | 0 | **真**（= range 末条 startOffset） |
   | #63 | 2237720 | 47878 | 2189842 | **诱饵**（求解器实际选了它） |

3. `attributeData` 落在**最后一个锚点 `assemblies` 之后的尾段间隙**：右侧没有锚点，
   位置完全由前面各节尺寸累加决定 → attributeData 尺寸一短，后面 6 节全部整体前移 3420，
   而重建的 6 道自验证门**全部自洽通过**（无缝拼接、rec 一致……），这就是静默错误，
   也正是 09-03 版 2920B 事故的同型问题（reanchor 就是为它加的回归防护）。
4. 为什么选错：尾段所有这些节的内容评分都是 **0.00**（attributeData 是明文随机字节，
   无签名；attributeDataRange 是 8 字节记录表，而评分器只有"12 字节三列单调"探针，
   对它无效）。实测复现：

   ```
   假设=诱饵#63 : 内容分合计 0.00  对齐分合计 2.80  Σ|phys−logical| = 33196
   假设=真值#45 : 内容分合计 0.00  对齐分合计 2.70  Σ|phys−logical| = 30576
   排序键 (score, -pads, -Σ|adj|) → 诱饵胜出（仅靠 0.1 分的"首 4 字节非零"噪声）
   ```
   即：**这次选对选错基本是噪声决定的**，靠 `reanchor_custom_attributes()` 事后纠正。

## 6. 遗留问题

### 6.1 写回的头三元组是"杂交体"（轻微、实际无害）

产物第 24 个三元组 = `(offset 47000098, size 2241140, count 47878)`：
size 被 reanchor 补成真值，但 count 仍是诱饵 #63 的 47878。

- 用真三元组 #45 重建一遍做逐字节对比：**只有 3 个字节不同**（offset 304–306，即该 count 字段
  47878 vs 2241140），**所有节数据完全一致** → 证明 3420 的修复把每一节都放对了。
- 规律：游戏第三字段对 `attributeData` 恒等于 range 末条 startOffset
  （08-06 参考：1773144 / 1773143，末条 start 也是 1773143；10-23：2231364 / 2231362）。
- 影响面：修复版 Il2CppDumper 用 `attributeDataRangeSize` 算条数、用
  `attributeDataOffset + range.startOffset` 定位，`attributeData` 的 size/count 都不参与
  （upstream 代码里 `attributeDataSize` 只声明不使用）→ **不影响 dump**。
  但任何把第三字段当"字节大小"的消费者会把 attributeData 截成 47KB；
  与真值 SHA 对照的自检也会因此对不上。

### 6.2 求解器只是"被救回来"（隐患）

`reanchor` 的成立条件：记录数 ≥1024、`|Δ| ≤ MAX_ADJ(0x8000)`、token 合法率 ≥97%、
记录数 ≥ count−2、`maxStart ≥ 0.8×ad_size`。任一不满足就退化为
"未命中强签名 → requires_review（两节边界不可硬校验）"或"拒绝自修"，
而重建门**仍然全 PASS** → 又会静默产出错文件。本版 Δ=+3420 属于幸运区间。

## 7. 建议修复（小改动，可消除本类 review）

1. **把属性表自校验前移成候选约束**（首选）：`attributeData` 槽位选候选时，
   直接要求「`prev_end + 前面各节尺寸 + cand.size` 处能起出合法 range 数组」
   （即 `scan_attribute_data_range` 返回 `delta == 0`）。本版会直接选中 #45，
   `review` 为空、无需事后修补。
2. 或加三元组形态约束：`attributeData.count` 应等于 range 末条 startOffset
   （等价于 `|size − count|` 极小；本版/08-06/10-23 都成立），诱饵 #63 的 47878 立刻被排除。
3. 修补尺寸时**同步修补 count**（或直接改选匹配的三元组），让写出的头自洽；
   重建门增加一条"字节流节 count ≈ size / == range 末条 startOffset"的检查。
4. `review` 文案补充判定依据（被选三元组 index、诱饵 vs 真值尺寸），
   便于人工复核时不必再翻 profile。

## 8. 附：文件大小账目（说明重建没丢东西）

```
原始 50,227,844 − 重建 50,221,602 = 6,242
  424  头部多余三元组（67×12=804  vs  标准 31×12+8=380）
2,472  头部之后、stringLiteral 之前的填充（熵 7.9241 bit/byte，256 种字节）
   10  节间 4 字节对齐 padding（1+4+1+2+2，实测全为 0x00）
3,336  文件尾填充（熵 7.9384 bit/byte）
```

两段填充高熵、对"header 密钥流续算"解密后仍非零 → **随机填充（反取证 padding），不是漏掉的节**，
重建时丢弃正确。

## 9. 复现脚本

`tmp/analyze_reanchor.py`、`tmp/probe_region.py`、`tmp/choice.py`、`tmp/crosscheck.py`、
`tmp/variant.py`、`tmp/junk.py`（均在 gitignore 的 `tmp/` 下）。
