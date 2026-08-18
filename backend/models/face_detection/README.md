# 人脸检测模型（可选）

本目录放置 OpenCV DNN 人脸检测模型。**人脸检测是可选能力，不参与四类垃圾检测主链路**：
缺失模型时 `services/face_detection.py` 会优雅降级（跳过人脸检测并给出提示），不影响上传/实时 YOLO 推理。

## 模型文件

| 文件 | 说明 |
|------|------|
| `deploy.prototxt` | SSD 网络结构定义 |
| `res10_300x300_ssd_iter_140000.caffemodel` | 预训练权重（约 10 MB） |

下载来源：OpenCV 官方人脸检测模型
`https://github.com/opencv/opencv/tree/master/samples/dnn/face_detector`

## 放置方式

将两个文件放入本目录，或通过环境变量指定其它路径：

- `FACE_DET_PROTO_PATH`（默认 `models/face_detection/deploy.prototxt`）
- `FACE_DET_CAFFE_PATH`（默认 `models/face_detection/res10_300x300_ssd_iter_140000.caffemodel`）

`caffemodel` 权重文件已被 `.gitignore` 排除，不入库；`prototxt` 可入库。
