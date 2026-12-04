"""Select PV examples by their actual indices into the checked records."""


def indexed(records, indexes, project):
    if not isinstance(indexes, list):
        return []
    result = []
    for index in indexes:
        if type(index) is not int or not 0 <= index < len(records):
            raise ValueError("invalid prepared observation index")
        value = project(records[index])
        if value is None:
            raise ValueError("invalid prepared observation")
        result.append(value)
    return result
