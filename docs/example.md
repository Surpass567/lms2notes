# 输出示例

下面是 `lms2notes all` 真实产出的一份 `*_PPT对照.md` 的节选（内容做了脱敏与精简）。

---

```markdown
# 生物信息学与生物信息管理 主楼C-406 2026-09-30 19:40:00-20:30:00 · PPT 对照

> 本文件由 **lms2notes** 自动生成：课堂回放 → 语音转写（FunASR）＋ 幻灯片 OCR（RapidOCR）。
> 文字为机器识别结果，可能存在错字/漏字，请以原课为准。

| 项目 | 值 |
|---|---|
| 讲次 | 第05讲 |
| 视频 | 20260930_1940_screen.mp4 |
| 幻灯片 | 42 页 |
| 讲稿 | 434 句 |
| 有讲解的页占比 | 90% |
| 平均每页停留 | 1.4 分钟 |

## 幻灯片 1（00:00:50 – 00:01:20）

**PPT 文字**

- Single nucleotide polymorphism
- SNPs are the most common type of genetic variation among people.
- Variations

**老师讲解**

- `00:00:52` 上节课我们讲到了典型的一些基因变异。
- `00:01:05` 这个 SNP 呢，中文叫单核苷酸多态性，读作 snips。
- `00:01:14` 要注意它只涉及一个位点，多了就叫结构变异了。

## 幻灯片 2（00:01:20 – 00:03:10）

**PPT 文字**

- Genomic structural variations
- Deletion: one or more contiguous nucleotides were excised.
- delins: an insertion and a deletion affecting two or more bases.

**老师讲解**

- `00:01:26` 那结构变异就多了，缺失、插入、倒位、还有拷贝数变化。
- `00:02:02` 缺失最直接的想法是什么？就是那个地方的读段突然少了。
- `00:02:41` 我们怎么从测序数据里看出这里少了一段？其实就三种信号。

## 幻灯片 3（00:03:10 – 00:04:05）

**PPT 文字**

- Calling deletion
- Read depth
- Split-read
- Abnormal read-pair (insert-size)

**老师讲解**

- `00:03:12` 第一个是读段深度，也就是 coverage。
- `00:03:30` 第二个叫拆分读段，一条读段跨过断点，一半在这边一半在那边。
- `00:03:48` 第三个是异常读段对，就是 insert size 不对了。
```

---

同时产出的 `*_逐句讲稿.md`：

```markdown
# 第05讲 · 逐句讲稿

- `00:00:52` 上节课我们讲到了典型的一些基因变异。
- `00:01:05` 这个 SNP 呢，中文叫单核苷酸多态性，读作 snips。
- `00:01:14` 要注意它只涉及一个位点，多了就叫结构变异了。
...
```

## 使用建议

- **复习**：只看 `PPT对照.md`，按小节标题（PPT 文字）当目录；
- **检索**：用 `逐句讲稿.md` 全文搜索关键词，定位到时间戳，再回视频跳转；
- **打印**：`PPT对照.md` 转成 PDF 打出来，考前翻比看视频快得多；
- **导入笔记软件**：Markdown 可以直接丢进 Obsidian / Typora / Notion。
