# 附录 B：SA-Co/Gold 详细定量评测 {#sec:saco_details}

为了更深入地剖析模型的实例分割能力，我们在{@tab:seg-saco-full}中报告了 SA-Co/Gold[@sam3]基准上的分类别细分性能。该基准在七个各具特色的子集上评估模型对多元名词短语查询的分割能力，涵盖 Metaclip、SA-1B、Crowded、Food&amp;Drink、Sports Equip.、Attributes 与 Wiki-Common。

<figure class="tbl" data-label="tab:seg-saco-full">
<table>
<thead>
<tr>
<th rowspan="2">模型</th>
<th colspan="3">Average</th>
<th colspan="3">Metaclip</th>
<th colspan="3">SA-1B</th>
<th colspan="3">Crowded</th>
<th colspan="3">Food&amp;Drink</th>
<th colspan="3">Sports Equip.</th>
<th colspan="3">Attributes</th>
<th colspan="3">Wiki-Common</th>
</tr>
<tr>
<th>$cgF_1$</th><th>$\mathrm{IL\_MCC}$</th><th>$pmF_1$</th>
<th>$cgF_1$</th><th>$\mathrm{IL\_MCC}$</th><th>$pmF_1$</th>
<th>$cgF_1$</th><th>$\mathrm{IL\_MCC}$</th><th>$pmF_1$</th>
<th>$cgF_1$</th><th>$\mathrm{IL\_MCC}$</th><th>$pmF_1$</th>
<th>$cgF_1$</th><th>$\mathrm{IL\_MCC}$</th><th>$pmF_1$</th>
<th>$cgF_1$</th><th>$\mathrm{IL\_MCC}$</th><th>$pmF_1$</th>
<th>$cgF_1$</th><th>$\mathrm{IL\_MCC}$</th><th>$pmF_1$</th>
<th>$cgF_1$</th><th>$\mathrm{IL\_MCC}$</th><th>$pmF_1$</th>
</tr>
</thead>
<tbody>
<tr><td colspan="25"><strong>在 SA-Co 上训练（Trained on SA-Co）</strong></td></tr>
<tr>
<td>SAM 3[@sam3]</td>
<td>54.1</td><td>0.82</td><td>66.1</td>
<td>47.3</td><td>0.81</td><td>58.6</td>
<td>53.7</td><td>0.86</td><td>62.6</td>
<td>61.1</td><td><strong>0.9</strong></td><td>67.7</td>
<td>53.4</td><td>0.79</td><td>67.3</td>
<td>65.5</td><td><strong>0.89</strong></td><td>73.8</td>
<td>54.9</td><td>0.76</td><td>72.0</td>
<td>42.5</td><td>0.70</td><td>60.9</td>
</tr>
<tr>
<td>SAM 3 + Llama 3.2 (ft)[@sam3]</td>
<td><strong>61.2</strong></td><td><strong>0.86</strong></td><td><strong>70.8</strong></td>
<td><strong>54.2</strong></td><td><strong>0.85</strong></td><td><strong>64.0</strong></td>
<td><strong>56.0</strong></td><td><strong>0.89</strong></td><td><strong>62.9</strong></td>
<td><strong>61.3</strong></td><td>0.88</td><td><strong>69.8</strong></td>
<td><strong>67.6</strong></td><td><strong>0.86</strong></td><td><strong>78.5</strong></td>
<td><strong>67.5</strong></td><td><strong>0.89</strong></td><td><strong>75.6</strong></td>
<td><strong>71.1</strong></td><td><strong>0.91</strong></td><td><strong>77.8</strong></td>
<td><strong>51.1</strong></td><td><strong>0.76</strong></td><td><strong>67.1</strong></td>
</tr>
<tr><td colspan="25"><strong>零样本（Zero-shot）</strong></td></tr>
<tr>
<td>gDino-T[@liu2024grounding_dino]</td>
<td>3.3</td><td>0.15</td><td>16.2</td>
<td>2.9</td><td>0.21</td><td>13.9</td>
<td>3.1</td><td>0.20</td><td>15.4</td>
<td>0.28</td><td>0.08</td><td>3.4</td>
<td>0.96</td><td>0.10</td><td>9.8</td>
<td>1.1</td><td>0.10</td><td>11.2</td>
<td>13.8</td><td>0.29</td><td>47.3</td>
<td>0.70</td><td>0.06</td><td>12.1</td>
</tr>
<tr>
<td>OWLv2[@minderer2023gowol]</td>
<td>24.6</td><td>0.57</td><td>42.0</td>
<td>17.7</td><td>0.52</td><td>34.3</td>
<td>13.3</td><td>0.50</td><td>26.8</td>
<td>15.8</td><td>0.51</td><td>30.7</td>
<td>32.0</td><td>0.65</td><td>49.4</td>
<td>36.0</td><td>0.64</td><td>56.2</td>
<td>35.6</td><td>0.63</td><td>56.2</td>
<td>21.7</td><td>0.54</td><td>40.3</td>
</tr>
<tr>
<td>LLMDet-L[@fu2025llmdet]</td>
<td>6.5</td><td>0.21</td><td>27.3</td>
<td>4.5</td><td>0.23</td><td>19.4</td>
<td>5.3</td><td>0.23</td><td>22.8</td>
<td>2.4</td><td>0.18</td><td>13.7</td>
<td>5.5</td><td>0.19</td><td>29.1</td>
<td>4.4</td><td>0.17</td><td>25.3</td>
<td>22.2</td><td>0.39</td><td>57.1</td>
<td>1.2</td><td>0.05</td><td>23.3</td>
</tr>
<tr>
<td>APE-D[@shen2024_aped]</td>
<td>16.4</td><td>0.40</td><td>36.9</td>
<td>12.6</td><td>0.42</td><td>30.1</td>
<td>2.2</td><td>0.22</td><td>10.0</td>
<td>7.2</td><td>0.35</td><td>20.3</td>
<td>22.7</td><td>0.51</td><td>45.0</td>
<td>31.8</td><td>0.56</td><td>56.5</td>
<td>26.7</td><td>0.47</td><td>57.3</td>
<td>11.6</td><td>0.29</td><td>39.5</td>
</tr>
<tr>
<td>DINO-X[@ren2024dinox]</td>
<td>21.3</td><td>0.38</td><td>55.2</td>
<td>17.2</td><td>0.35</td><td><strong>49.2</strong></td>
<td>19.7</td><td>0.48</td><td><strong>40.9</strong></td>
<td>12.9</td><td>0.34</td><td>37.5</td>
<td>30.1</td><td>0.49</td><td>61.7</td>
<td>28.4</td><td>0.41</td><td><strong>69.4</strong></td>
<td>31.0</td><td>0.42</td><td><strong>74.0</strong></td>
<td>9.7</td><td>0.18</td><td>53.5</td>
</tr>
<tr>
<td>Gemini 2.5[@gemini25]</td>
<td>13.0</td><td>0.29</td><td>46.1</td>
<td>9.9</td><td>0.29</td><td>33.8</td>
<td>13.1</td><td>0.41</td><td>32.1</td>
<td>8.2</td><td>0.27</td><td>30.3</td>
<td>19.6</td><td>0.33</td><td>59.5</td>
<td>15.1</td><td>0.28</td><td>53.5</td>
<td>18.8</td><td>0.30</td><td>63.1</td>
<td>6.5</td><td>0.13</td><td>50.3</td>
</tr>
<tr>
<td><strong>Vision Banana</strong> + Gemini 3.1 Flash-Lite</td>
<td><strong>47.5</strong></td><td><strong>0.84</strong></td><td><strong>56.0</strong></td>
<td><strong>38.0</strong></td><td><strong>0.81</strong></td><td>46.7</td>
<td><strong>33.5</strong></td><td><strong>0.84</strong></td><td>39.8</td>
<td><strong>34.4</strong></td><td><strong>0.83</strong></td><td><strong>41.2</strong></td>
<td><strong>57.2</strong></td><td><strong>0.88</strong></td><td><strong>64.8</strong></td>
<td><strong>63.0</strong></td><td><strong>0.92</strong></td><td>68.2</td>
<td><strong>58.8</strong></td><td><strong>0.86</strong></td><td>68.7</td>
<td><strong>47.4</strong></td><td><strong>0.76</strong></td><td><strong>62.3</strong></td>
</tr>
</tbody>
</table>
<figcaption>SA-Co/Gold 全部七个子集上的实例分割定量结果。除本文方法外，表中其余评测数据均引自 SAM 3 原论文[@sam3]；本文方法采用官方 SA-Co 评测代码库计算得出。</figcaption>
</figure>

我们采用 SA-Co 评测官方确立的三项指标：

- **正例微平均 $F_1$（$pmF_1$）**：在全部正查询（即目标名词短语存在于图像中）上计算的微平均 $F_1$ 得分，在 $[0.5 : 0.05 : 0.95]$ 共 $10$ 个 IoU 阈值上评估预测掩码的精确率与召回率。
- **图像级二元相关系数（$\mathrm{IL\_MCC}$）**：评估模型判定某一名词短语查询在图像中是否存在时的二分类准确率（基于列联表相关系数）。
- **分类门控 $F_1$（$cgF_1$）**：将 $pmF_1$ 与 $\mathrm{IL\_MCC}$ 结合起来的主要统一指标：
$$ {#eq:cgf1}
cgF_1 = 100 \cdot pmF_1 \cdot \mathrm{IL\_MCC}
$$

在零样本迁移设定下，Vision Banana（配合 Gemini 3.1 Flash-Lite 进行正负查询过滤）在该基准上展现了最先进性能，超越了 OWLv2、DINO-X 与 APE-D 等专家模型。固然，我们强劲的 $\mathrm{IL\_MCC}$ 得分可归因于 Gemini 的判别能力，且既有工作若搭配多模态大语言模型同样会从中受益；但即便如此，Vision Banana 在直接衡量开放词汇分割质量的核心指标 $pmF_1$ 上依然取得了最先进结果，而这正是本文关注的重点。
