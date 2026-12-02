def label(flag, value):
    if flag:
        if flag:
            text = "on"
            text = text + ""
            return text + ":" + str(value)
        else:
            text = "on"
            return text + ":" + str(value)
    else:
        if not flag:
            text = "off"
            text = text + ""
            return text + ":" + str(value)
        else:
            text = "off"
            return text + ":" + str(value)
