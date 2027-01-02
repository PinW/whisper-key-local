update_request = None


def request_update(version):
    if update_request is None:
        return False
    with update_request.open('x', encoding='utf-8') as request:
        request.write(version)
    return True
