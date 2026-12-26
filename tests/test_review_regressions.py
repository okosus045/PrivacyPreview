import unittest
from PIL import Image
from privacypreview import parse_tsv, redact

class ReviewRegression(unittest.TestCase):
    def test_credential_tail_mask_covers_bearer_and_multiword_values(self):
        header='level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n'
        words=[
            (1,0,0,90,20,"Authorization:"),(1,100,0,50,20,"Bearer"),(1,160,0,140,20,"FIXTURE_TOKEN_123"),
            (2,0,40,80,20,"Password:"),(2,90,40,60,20,"fixture"),(2,160,40,130,20,"second-word")]
        tsv=header+'\n'.join(f'5\t1\t1\t1\t{line}\t{i}\t{x}\t{y}\t{w}\t{h}\t95\t{text}'
                             for i,(line,x,y,w,h,text) in enumerate(words,1))+'\n'
        regions=parse_tsv(tsv,360,80)
        image=redact(Image.new("RGB",(360,80),"white"),regions)
        for pixel in [(161,5),(299,5),(161,45),(289,45)]:
            self.assertEqual(image.getpixel(pixel),(0,0,0))
        self.assertNotIn("FIXTURE_TOKEN_123",str(regions))
