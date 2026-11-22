<template>
  <footer class="site-footer">
    <div class="container site-footer__inner">
      <div>
        <b>OPTIC-ARCHIVE // 视觉识别评测终端</b><br />
        ENGINE v2.4 · KD-MobileNetV3-Small · CPU FP32<br />
        古典测绘档案 × 硬朗终端粗野主义
      </div>
      <div class="site-footer__cols">
        <div>
          MODEL<br />
          <b>student_kd_mnv3.pth</b><br />
          1.52M params · 4.3 ms
        </div>
        <div>
          DATASET<br />
          <b>730 imgs / 5 classes</b><br />
          test 144 · 无泄漏口径
        </div>
        <div>
          BACKEND<br />
          <b>FastAPI + SQLite</b><br />
          <a class="link-invert" :href="docsUrl" target="_blank" rel="noreferrer">/docs</a>
        </div>
      </div>
    </div>
    <div class="container" style="padding-bottom: 16px">
      <div class="label" style="line-height: 1.8">
        DISCLAIMER：部署模型 ECE≈0.139，置信度偏乐观；识别框为“分类器 + 启发式区域提议”，
        非训练过的检测头。OCR 引擎未部署，仅输出文本候选区域。本页面为本地演示项目，识别结果不作工业判据。
      </div>
    </div>
  </footer>
</template>

<script setup>
import { API_ORIGIN } from '../lib/api'

const docsUrl = `${API_ORIGIN}/docs`
</script>
