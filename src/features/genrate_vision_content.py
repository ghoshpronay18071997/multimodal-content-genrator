def get_vision_response(prompt,model,image):
    if prompt!="":
        resp__ = model.generate_content([prompt,image])
    else:
        resp__ = model.generate_content(image)
    return resp__.text