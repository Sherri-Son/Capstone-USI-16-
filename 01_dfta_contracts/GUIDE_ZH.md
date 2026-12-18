# Dollaride 数据整理代码包：中文使用说明

这个代码包用于重新生成 `reference/Dollaride_Capstone_Dataset_EN.xlsx` 中的七张表。它保留了之前实际使用的历史代码，并新增了可以在其他电脑和 JupyterLab 中运行的 Python 适配流程。

**原来的 Excel 不是“把所有 PDF 全部重新提取一遍”得到的。** 它合并了四类信息：合同 PDF 中的关键字段、sponsor 提供的合同汇总 Excel、年度服务量 Excel，以及 Transportation RFP 中的机构目录和 ZIP—Community District 对照信息。并非每页合同条款都转换成了数据。

**本包不附带原始 PDF、两个源 Excel 或 FOIL ZIP。** 这些原始文件留在用户本机。发给队友后，队友需要先从你们原来的共享位置取得原始 ZIP，才能运行。包内的参考成品 Excel 和历史提取缓存都是衍生文件，不能代替原始输入。

## 一、最简单的运行方法

1. 解压代码包，保留里面的文件夹结构。
2. 下载或复制原始 FOIL ZIP，放进本包的 `inputs` 文件夹：

   ```text
   inputs/FOIL Request-20261105T022416Z-1-001.zip
   ```

   你这台电脑上原始 ZIP 的位置是：

   ```text
   C:/Users/wmdgod/Desktop/2026fall/capstone/FOIL Request-20261105T022416Z-1-001.zip
   ```

   不需要手动解压。程序只读取 ZIP 内 `Department of Aging` 文件夹中需要的文件，不提取或分析其中的 DOH、NYC H+H 材料。

3. 在代码包文件夹中打开终端。准备本包时使用的 Python 版本是 3.12。安装依赖并启动 JupyterLab：

   ```bash
   python -m pip install -r requirements.txt
   python -m jupyter lab
   ```

   可以使用单独的虚拟环境。如果你已经有 JupyterLab，要确保依赖安装在当前 notebook 所选 kernel 对应的 Python 环境中。也可以在 notebook 单元格里执行 `%pip install -r requirements.txt`，按提示重启 kernel。

4. 在 JupyterLab 中打开 `Reproduce_Dollaride_Dataset.ipynb`。检查配置单元格中的输入 ZIP 和输出路径，选择正确的 Python kernel，再依次运行单元格，或选择 **Restart Kernel and Run All Cells**。提取过程中保持该单元格运行。
5. 查看本次运行生成的 `outputs/audit/reproduction_check.json`。重点看 `comparison_passed` 和 `mismatches`。**生成了 Excel 文件，不等于已经通过全部比对。**

程序在本机读取文件、提取和导出，不调用 ChatGPT、其他大模型、付费 API、在线 OCR 或实时网页数据。取得 ZIP 和首次安装 Python 依赖时可能需要联网。

也可以不用 notebook，在代码包文件夹中直接运行：

```bash
python src/pipeline.py --archive "inputs/FOIL Request-20261105T022416Z-1-001.zip" --output outputs
```

ZIP 可以放在别的位置，把 `--archive` 改成实际路径即可。`--output` 可以指定新的输出文件夹；同一输出文件夹中的生成结果可能被覆盖。程序不修改原始输入和参考 Excel。

## 二、七张表分别是什么

下表的行数是**参考 Excel 中的数据行数，不含标题行**，也是本次复现的目标规模。实际运行结果和是否一致，要看本次 audit 文件。

| 表名 | 数据行 | 一行代表什么、从哪里来 | 不能怎样理解 |
|---|---:|---|---|
| Aging Contracts | 125 | 一份合同文件。包括108份OAC/OACN合同、9份FY2024–2026交通合同、8份较早的交通续约。PDF字段再按来源文件名连接合同汇总Excel。 | 125份合同不等于125家独立机构，更不等于125辆车；也不是Dollaride自己签的125份合同。 |
| Transport Budgets | 43 | 一份专门交通合同在一个财政年度的预算：9×3年＋8×2年。 | 是历史合同计划预算，不是实际支付、单次车费或现有运营成本。 |
| Aging Service Plans | 502 | 一份合同、一个财政年度、一个服务类别的计划量。 | 计划量不是实际完成量；不同单位不能直接加起来。 |
| Aging Service Areas | 332 | 一份合同与一个borough/Community District的覆盖关系。 | 一份合同可以对应多行；不能把完整合同量重复算给每个地区。 |
| Annual Service Volumes | 134 | 一个program label，附FY2023–FY2026年度值，来自年度服务量Excel的隐藏原始工作表。 | `Adjusted_Service_Units`精确定义尚未确认；不能直接叫WAV行程或AAR需求。FY2026完整性也未确认。 |
| OAC Transport Directory | 80 | Transportation RFP中一条FY2023机构目录，含地址、服务说明、时间和原表所列平均每周单程服务量。 | 是历史目录，不代表目前仍运营、现有车辆数或实时需求。 |
| ZIP CD Crosswalk | 274 | RFP里列出的一个ZIP与一个Community District的关联。 | ZIP和CD可能多对多；不是完整边界包含关系、census tract对照表，也没有分摊权重。 |

原始 Aging 文件夹有 **127份PDF＝125份合同＋2份RFP**。RFP是采购说明和参考材料，提供定义、目录等信息，不能当成另外两份已签合同。

## 三、哪些信息来自两个原始 Excel

**合同汇总：`DFTA_Contracts_Summary.xlsx`。**

使用 `DFTA Contracts` 工作表，第3行A:U是字段名，第4–124行是121条明细。U列是来源PDF文件名；程序使用完全一致的文件名连接，不用相似机构名称猜测。Q列是机构Principal Address，R列DFTA PIN，S列EPIN，T列合同号。最后的分析Excel只保留其中部分字段。

125份合同里有4份较早续约不在这121条汇总明细中，因此相关登记字段保留缺失。机构登记/办公地址不能直接视为老人上车点、服务设施、车辆驻点或充电地址。

**年度服务量：`Annual_rides_by_volume.xlsx`。**

程序读取隐藏工作表 `OAC and Transportation Service`。L5:O5的字段是 `NYC_Fiscal_Year`、`sf_program_type_name`、`sf_name`、`Adjusted_Service_Units`，再把原始年度记录整理成134个program的宽表。可见工作表 `Contracted Provider` 用于交叉检查。

如果可见表显示0，但隐藏原始表没有那条program-year记录，代码保留缺失并添加状态说明，**不会自动把它当成实际服务量为0**。年度program名称与合同机构、服务地区之间也没有自动获得可靠对应关系。

## 四、历史代码与新代码有什么区别

`original_scripts/` 保存原来使用过的历史脚本，方便查看数据怎么处理。这些脚本中有本机绝对路径、旧中间CSV/JSON依赖、JavaScript导出工具，以及不属于最终Aging七表的其他历史分析代码。因此不能假设每个历史脚本复制到别人的电脑就能直接运行。`audit/original_code_manifest.json` 记录了这些文件的来源和hash。

这次新增的入口是 `src/pipeline.py`，按下面顺序运行：

1. 按 `reviewed_inputs/source_manifest.json` 核对ZIP中129个Aging输入文件的hash，只把需要的文件暂存到输出目录。
2. 调用 `src/regenerate_inputs.py` 重新读取PDF，生成合同清单、OAC交通计划、专门交通合同三个中间JSON。
3. 使用 `src/legacy/` 中保留的整理规则，重新检查有关PDF页，保留缺失和冲突。
4. 连接合同汇总Excel，读取年度服务量Excel。
5. 提取RFP中的机构目录和ZIP/CD关系，筛选最终七张表。
6. 使用 **openpyxl** 导出英文Excel，替代原来的JavaScript/artifact-tool导出依赖。目标是数据、字段、表顺序和类型一致，不承诺文件字节或外观完全一样。
7. 与参考Excel逐单元格比较，并保存结果。参考Excel只用于比对，不拿它的数据填充新的提取结果。

为了避免重复读取大量与分析无关的合同正文，默认使用 `reviewed_inputs/page_manifest.json` 定位OAC关键页；先核对PDF的SHA256，再去原PDF读取字段。这个定位文件只提供页码，不提供服务量数值。17份专门交通合同/续约读取全文；108份OAC/OACN长合同主要读取相关关键页。**这不等于重新做了一次全部合同页的法律审阅。**

`reviewed_inputs/` 中同时保留历史提取JSON，供查看和追溯。默认完整运行会生成新的缓存，不把历史JSON中的测量值直接当成这次重新提取的结果。

## 五、人工规则在哪里、为什么保留

这套程序针对你们收到的这一批固定格式文件，**不是适用于任意合同的通用PDF/OCR工具**。换成扫描件、其他年份的模板或修改后的Excel，可能需要重新审查代码。遇到hash或结构不匹配，不应为了让程序继续运行而直接删掉检查。

需要透明说明的规则包括：

- 8份FY2022–FY2023短续约的计划单位、下方预算总额和地区列表，原脚本保留了之前人工核对的字典。它们不是每次运行时由AI重新推算出来的。下游合同整理步骤还会再次读取原文中的续约期限、计划量等字段。
- W19的Transportation表在PDF物理页98，是跨页的特殊情况。空白、横杠、明确数字0、没有该行，分别保留，不能统统变成0。
- 合同年代、财政年度列、服务说明和部分常数是这批材料的特定规则。例如group最少5人不能变成“每趟实际恰好5人”。
- individual rides、group rides、OAC合并服务单位和早期续约的未明确定义TRAN单位分别保存。年度表的`Adjusted_Service_Units`又是另一种来源指标，不能随便混算。
- 原材料本身有金额或日期冲突。例如C86正文上限与Appendix C总额不同。程序保留原始值和冲突标记，而不是悄悄改成看起来一致的数字。

运行后，`outputs/work/regenerated_inputs/regeneration_audit.json` 会列出人工字典、固定规则、代码hash和提取范围。自动重跑本身不等于新做过人工视觉核验，因此生成结果不会声称“本次所有页面都已人工看过”。

合同审计保留了5个源文件冲突，见 `outputs/raw_csv/aging_quality_issues.csv`：续约 **196、367、44Z** 的上方年度预算表与下方金额不一致；**C75** 正文与Appendix写的合同期限不一致；**C86** 正文支付上限为 **2,760,170美元**，Appendix总额为 **2,659,800美元**。最终七表经过字段精简，不一定把每个冲突的细节都展示出来；应同时查看审计。这些冲突没有被悄悄“修正”。

## 六、“补充数据”实际上补充了什么

机构目录、ZIP/CD关系、来源页码、状态标签和技术ID，让现有材料更容易分析和追溯。它们不是后来获取的乘客出行数据。其中ID是代码生成的技术标识，不应误称为政府原始唯一ID；状态和单位标签也包括明确记录的整理判断。

这七张表**没有**乘客逐次OD、census tract层面的需求、WAV车辆清单、未满足需求或充电选址可行性数据。它也不包含另外的NYC H+H付款/合同、DOH申请记录、MTA、TLC、人口普查指标或充电桩数据。要加这些数据，需要另外获取、核对定义和连接方式。

目前的地理信息主要是“合同写明服务哪些地区”，不能直接解释成“这些地区的人实际去了哪里”。机构地址不是居民需求位置；同一合同服务多个CD时，没有依据把计划量平均分配，或把全部计划量分别赋给每个CD。计划服务、年度报告值、当前供应能力和未满足需求是不同概念。

## 七、运行后看哪些文件

| 默认路径 | 用途 |
|---|---|
| `outputs/Dollaride_Capstone_Dataset_Reproduced.xlsx` | 重新生成的七表Excel |
| `outputs/analysis_csv/` | 最终选择的七张分析表 |
| `outputs/csv/`、`outputs/raw_csv/` | 较完整的提取和整理中间表，包括最终Excel没有选入的字段 |
| `outputs/metadata/` | 字段对应、表结构、筛选规则和导出数据 |
| `outputs/audit/source_validation.json` | 本次实际源文件hash核对 |
| `outputs/audit/summary_join.json` | 汇总Excel的121条匹配与4份未匹配续约 |
| `outputs/audit/annual_source_cells.csv` | 年度数值对应的原始单元格 |
| `outputs/audit/aging/validation.json` | 合同检查和保留的源文件冲突 |
| `outputs/work/regenerated_inputs/regeneration_audit.json` | 人工规则和本次PDF提取范围 |
| `outputs/audit/reproduction_check.json` | 最终逐单元格复现比对结果 |

这份说明不替尚未完成的运行宣布通过。应看本次生成的`comparison_passed`。如果程序在比对前失败，输出目录中上一次留下的旧报告不能证明这一次通过；比较不同修订时，建议使用新的输出文件夹。

**复现一致，只说明按照这套流程得到的数据与参考表一致，不等于每个解释都已经独立证实。** 历史CSV、旧JSON和旧审计可能来自同一套上游规则，它们相互一致不能当成多个独立来源的确认。发现差异或冲突时，仍应回到原PDF页或Excel单元格；涉及服务单位和当前运营状态的问题，可能还要问sponsor。

## 八、常见报错

- **找不到ZIP**：先取得原始文件，再检查notebook配置里的`ARCHIVE`路径。参考成品Excel不能代替ZIP。
- **source revision/hash不匹配**：核对是否是预期版本。ZIP重新打包不一定有问题，关键是所需成员文件内容是否相同；源文件内容变了，需要人工审查后再更新manifest。
- **缺少Python包**：在当前notebook的kernel环境中安装`requirements.txt`，然后重启kernel。
- **PDF字段解析失败**：保留报错中的文件名和页码，检查原页；不要用0填补未解析结果。
- **最终单元格不一致**：查看`outputs/audit/reproduction_check.json`列出的表名、单元格和差异。不要覆盖参考Excel来掩盖差异。

请保留原始ZIP不变，以便每次结果都能追溯到实际收到的源文件版本。
