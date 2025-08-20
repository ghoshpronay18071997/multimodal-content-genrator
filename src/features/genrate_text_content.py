def GenrateContent(model, user_prompt):
    resp__ = model.generate_content(user_prompt)
    return resp__.text