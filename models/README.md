# Локальные модели

Оригинальные файлы ONNX загружены без изменений. Все вычисления идут на Mac.

| Файл | Происхождение | Лицензия |
| --- | --- | --- |
| depth.onnx | [Depth Anything V2 Small](https://huggingface.co/onnx-community/depth-anything-v2-small/blob/main/onnx/model.onnx), ONNX Community | Apache 2.0 |
| modnet.onnx | [MODNet](https://huggingface.co/Xenova/modnet/blob/main/onnx/model.onnx), Xenova | Apache 2.0 |
| yunet.onnx | [YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet), Shiqi Yu, OpenCV Zoo | MIT |
| face_landmarks.onnx | [Face Mesh V2 в ONNX](https://huggingface.co/naklitechie/face-landmarks-onnx), конвертация модели MediaPipe, naklitechie | Apache 2.0 |
| canonical_face_model.obj | [Google MediaPipe, связи между точками](https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/modules/face_geometry/data/canonical_face_model.obj) | Apache 2.0 |

В face_relief.py использованы [номера точек контуров MediaPipe](https://github.com/google-ai-edge/mediapipe/blob/master/mediapipe/python/solutions/face_mesh_connections.py), Copyright 2021 The MediaPipe Authors, Apache 2.0. Из файла OBJ читаются только индексы треугольников. Координаты лица определяются по каждой фотографии с помощью [Face Mesh V2](https://storage.googleapis.com/mediapipe-assets/Model%20Card%20MediaPipe%20Face%20Mesh%20V2.pdf).

Тексты лицензий лежат в LICENSE.txt и LICENSE-yunet.txt. Контрольные суммы SHA-256 приведены в SHA256SUMS.
