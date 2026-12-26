def compare(a, b):
    left = a.split(".")
    right = b.split(".")
    return (left > right) - (left < right)
