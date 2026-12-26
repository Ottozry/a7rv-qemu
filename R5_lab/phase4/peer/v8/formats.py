"""ILCE-7RM5 pixel counts indexed by the committed AppFw settings."""
PREVIEW=((640,426),(568,426),(640,360),(426,426),(640,396),(640,268),(532,426),(640,346))
# Sony ILCE-7RM5, TP0003057051. 3:2, 4:3, 16:9, 1:1.
SIZES=(((9504,6336),(8448,6336),(9504,5344),(6336,6336)),
       ((6240,4160),(5552,4160),(6240,3512),(4160,4160)),
       ((4752,3168),(4224,3168),(4752,2672),(3168,3168)))

def dimensions(selection,aspect,crop):
    if selection not in (0,1,2) or not 0<=aspect<4:
        raise ValueError('unsupported native still size')
    return SIZES[max(selection,int(bool(crop)))][aspect]
MAX_JPEG=32<<20
MAX_RAW=120<<20

