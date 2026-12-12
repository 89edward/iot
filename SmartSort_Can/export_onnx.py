import torch, onnx
from pathlib import Path
from torchvision.models import mobilenet_v3_small
root=Path(__file__).resolve().parent
m=mobilenet_v3_small(num_classes=3)
m.load_state_dict(torch.load(root/'smartsort.pth',weights_only=True))
m.eval()
torch.set_num_threads(3)
torch.onnx.export(m,torch.zeros(1,3,224,224),root/'sort.onnx',opset_version=12,input_names=['image'],output_names=['logits'],dynamo=False)
model=onnx.load(root/'sort.onnx')
onnx.checker.check_model(model)
