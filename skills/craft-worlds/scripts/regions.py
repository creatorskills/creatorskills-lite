"""Traditional motifs only. The source notes identify lineages, never input images."""
LIBRARY = {
    # Name, material and process, the physical way out, foley cue.
    "Japan": [
        ("Ukiyo-e", "a woodblock print on cream mulberry paper, with fine carved outlines, bokashi shading and visible grain", "dive into the curl of the great printed wave", "paper rustle"),
        ("Washi lantern", "warm light passing through mulberry paper over curved bamboo ribs", "leap through the round window in the lantern wall", "paper rustle"),
        ("Arita porcelain", "cobalt lines fired beneath a translucent glaze and small overglaze accents", "leap over the bright rim of the bowl", "ceramic ping"),
        ("Nishijin", "patterned silk brocade woven through bands of gilt thread", "run through a raised loop of brocade", "thread rustle"),
        ("Maki-e", "gold dust fixed into polished black urushi lacquer", "run under one corner of the lacquer as it peels up like a page", "lacquer tap"),
        ("Kintsugi", "gold lacquer seams connecting fragments of a repaired bowl", "leap across a gap where two fragments part", "ceramic ping"),
        ("Origami", "folded chiyogami with repeating hemp-leaf stars and sharp creases", "drop into the last paper valley as it unfolds", "paper rustle")],
    "Korea": [
        ("Moon jar", "milk-white porcelain under a soft, slightly uneven glaze", "drop through the round dark mouth of the jar", "ceramic ping"),
        ("Sanggam", "white and black clay inlay beneath a celadon glaze", "dive through a swelling glazed ripple", "ceramic ping"),
        ("Najeon", "iridescent mother-of-pearl fitted flush into dark lacquer", "run under a tall pearl arch", "shell tap"),
        ("Hanji", "fibres pressed directly into translucent mulberry paper", "burst through a web of damp fibres", "paper rustle"),
        ("Bojagi", "patches of translucent ramie stitched along narrow seams", "slip through a seam as it parts", "cloth rustle"),
        ("Dancheong", "painted lotus brackets and green and red bands on a timber beam", "round the curved end of a rafter", "wood tap"),
        ("Minhwa", "bold folk brush contours and mineral colours on paper", "slip under a pine bough as the paper rolls", "paper rustle")],
    "Southeast Asia": [
        ("Peranakan tile", "raised floral relief in a glazed Straits tile", "pass behind a tall raised petal", "tile ping"),
        ("Nyonya beadwork", "minute glass beads sewn along the curves of a peony", "slide down an arching bead strand", "glass ping"),
        ("Javanese batik", "indigo and ochre wax-resist dye in cotton", "follow a wax line down into a deep fold", "cloth rustle"),
        ("Thai Benjarong", "polychrome enamel fired in fine bands on Thai porcelain", "round a gilded bowl lip", "ceramic ping"),
        ("Wayang kulit", "pierced and painted hide lit from behind on a Javanese shadow screen", "pivot behind the edge of the screen", "wood tap"),
        ("Vietnamese lacquer", "shell and lustrous pigment polished into layered lacquer", "dive into a polished reflection", "shell tap"),
        ("Đông Hồ", "flat vegetable colours and dark woodblock outlines on shell-dusted paper", "roll beneath a sheet of fresh print", "paper rustle"),
        ("Songket", "metallic supplementary weft woven through a cloth ground", "leap through a loop of gilt thread", "thread rustle")],
}

# How each craft becomes a place the subject can run through.
# body: what the subject itself is made of. place: what surrounds it. footing: what it touches. light: light and lens.
STAGING = {
    "Ukiyo-e": dict(
        body="its body is bare cream printing paper, drawn with fine dark carved outlines and rows of small printed scallops, with its own colours laid in as flat block-printed inks and a touch of indigo in the shadows; the body is pale, never solid blue, and drawn flat like the rest of the print, with no modelled shading",
        place="the open sea of a great woodblock print. A towering indigo wave with clawed white foam rises on the left and curls right over the subject; rolling indigo swells fill the whole foreground and run off both edges; behind them is a wide, empty cream sky of bare wood grain with a few flecks of spray",
        footing="on the crest of the nearest wave, feet just touching the foam and kicking up drops",
        light="Low side view at the water line. Clean printed inks and even daylight, with the paper and block texture visible everywhere"),
    "Washi lantern": dict(
        body="its body is a small glowing paper lantern: smooth, taut panels of translucent mulberry paper with long fibres over a curved net of thin bamboo ribs that follows its form from nose to tail, lit from inside, with curls or feathers left out; hard parts such as horns, claws or beak are wound paper",
        place="the inside of an enormous round paper lantern, as large as a hall. Its curved amber paper walls and bamboo ribs wrap around and over the subject; a round window with a bamboo frame is open in the wall on the right, with red maple leaves in the dusk outside; soft leaf shadows lie on the paper",
        footing="just above the glowing paper floor in mid-bound, with its own soft shadow below",
        light="Warm light comes through the paper from every side. A few out-of-focus maple leaves in the near corner"),
    "Arita porcelain": dict(
        body="its body is rounded white porcelain under a wet-looking glaze, with cobalt brush lines for its curls, fur or feathers and small touches of iron red and gold on the hard parts",
        place="the inside of an enormous porcelain bowl. The glazed white wall sweeps up around the subject like the side of a valley, painted in cobalt with pines, clouds and waves; the bright curved rim crosses the top right with daylight beyond",
        footing="on the curved inner wall, with its reflection sliding in the glaze under its feet",
        light="Cool window light with long highlights along the glaze. A soft red overglaze blossom near the lens"),
    "Nishijin": dict(
        body="its body is smooth, padded silk brocade like a finely sewn cushion, covered with woven patterns of swirls, chrysanthemums and gold cloud bands in place of curls, fur or feathers, with seams along the limbs and hard parts wrapped in gilt thread",
        place="a range of hills made from heavy silk brocade. Deep folds woven with chrysanthemums, maple and gold cloud bands roll away in every direction; a loop of brocade stands up like an arch on the right; fine warp threads stretch overhead like rain",
        footing="over the top of a fold, which dents under its feet",
        light="Late sun rakes across the folds so that the gilt thread sparkles. A soft edge of brocade near the lens"),
    "Maki-e": dict(
        body="its body is glossy black lacquer, with every curl, tuft or feather edged in a raised line of gold dust, hard parts in solid gold leaf and large glossy dark eyes ringed with a thin line of mother-of-pearl",
        place="a broad black lacquer tray at night, as wide as a lake. Gold pampas grass stands on both sides, a thin gold crescent moon hangs in the dark, and drifts of gold dust blow across; the raised lacquer rim with its thin gold edge runs in one curve around the whole far side and the near corner, so that it is clearly a tray, with a blur of autumn red beyond it",
        footing="on the mirror-black surface, with a clear reflection under its feet and gold dust swirling behind",
        light="Dark scene with a warm low light that catches the gold. Low lens near the lacquer, shallow focus"),
    "Kintsugi": dict(
        body="its body is smoky grey-green glazed stoneware in fitted fragments, joined by raised, shining seams of gold lacquer, with hard parts in plain gold",
        place="a valley built from the huge curved fragments of one repaired bowl. Glazed slabs lean and overlap on all sides, and wide gold seams run between them like paths and streams; on the right two fragments part and light comes through the gap",
        footing="along a raised gold seam, with chips of glaze skipping from its feet",
        light="Soft side light with bright glints along the gold. The broken edge of a fragment near the lens"),
    "Origami": dict(
        body="its body is folded from patterned chiyogami paper, with rounded volumes made from many small crisp folds, visible creases and hard parts in plain gold paper",
        place="a mountain valley folded from paper. Sharp ridges of chiyogami with hemp-leaf stars rise on both sides, folded paper trees line the slope and a pleated blue paper river runs beside the path; on the right the paper is opening flat",
        footing="along a creased paper path that springs under its feet",
        light="Clear morning light from one side, crisp fold shadows. A soft paper leaf near the lens"),
    "Moon jar": dict(
        body="its body is rounded milk-white porcelain with a soft glaze, its markings brushed in pale iron brown and grey under the glaze, with faint crackle and pooled highlights",
        place="a landscape of giant white moon jars at dusk. Their great round shoulders rise on every side like snow hills, one behind another, and warm light falls from a paper lattice screen far behind; the round dark mouth of the nearest jar opens on the right",
        footing="over the broad shoulder of the nearest jar, with a soft reflection under its feet",
        light="Quiet side light with a warm glow on one side and blue shade on the other. The blurred curve of a jar near the lens"),
    "Sanggam": dict(
        body="its body is smooth grey-green celadon, hard and glassy like a glazed figurine, with its markings inlaid as clean flat shapes of white and black clay beneath a clear, finely crackled glaze",
        place="the inside of a vast celadon bowl like a still green lagoon. The glazed wall curves up around the subject, inlaid with white clouds, willow and reeds; the glaze swells into a smooth standing ripple on the right",
        footing="across the pooled green glaze, thick and glassy, which dimples in slow rings under its feet",
        light="Soft daylight through green glaze, with long clear highlights. Inlaid reeds out of focus near the lens"),
    "Najeon": dict(
        body="its body is black lacquer closely set with thin pieces of mother-of-pearl that flash pink, green and blue, with its markings cut in pearl and fine silver wire along the edges",
        place="a night garden on a black lacquer chest, as wide as a park. Mother-of-pearl pines, rocks and drifting clouds stand up from the lacquer on both sides, a large pearl moon is low behind them, and a tall pearl arch rises on the right",
        footing="on the polished black lacquer, with a shimmering reflection under its feet",
        light="Dark scene with a cool moving light that makes the pearl change colour. A blurred pearl branch near the lens"),
    "Hanji": dict(
        body="its body is a paper sculpture built from overlapping torn sheets of off-white mulberry paper, with long loose fibres at every edge and its markings laid on in strips of ink-grey and softly dyed paper; pale all over, with light passing through the thin parts",
        place="a path between tall hanging sheets of handmade paper. Backlit sheets with long fibres hang on both sides and overlap into the distance, a wooden lattice door glows behind them, and on the right a web of damp fibres stretches across the way",
        footing="on layers of thick paper that give softly under its feet",
        light="Morning light through paper, pale gold and white. A torn paper edge out of focus near the lens"),
    "Bojagi": dict(
        body="its body is a sewn patchwork: flat square and triangular pieces of crisp ramie and silk in several clear colours, joined by thick raised seams with visible stitches, with its markings as darker pieces of cloth",
        place="the courtyard of an old Korean wooden house, hung with a few enormous sewn wrapping cloths. Each cloth is pieced from uneven translucent rectangles in white, soft red, yellow, blue and jade, and they fill like sails on both sides with the tiled roof behind; coloured light falls through them across the ground; a seam is parting in the cloth on the right",
        footing="on a rippling sheet of white ramie, pulling small folds under its feet",
        light="Bright sun behind the cloth, so that the seams draw dark lines. A soft corner of cloth near the lens"),
    "Dancheong": dict(
        body="its body is carved, painted timber in bands of green, red, blue and white, with its markings in clean brushed lines and worn wood grain at the edges",
        place="the top of a great painted beam under the eaves of a wooden hall. Lotus brackets and green and red rafters repeat into the distance on both sides and overhead, open sky shows between them, and the curved end of a rafter reaches in on the right",
        footing="along the painted beam, high above the courtyard",
        light="Late sun enters under the eaves and warms the painted edges. A blurred lotus bracket near the lens"),
    "Minhwa": dict(
        body="its body is painted on paper in warm mineral colours, with bold uneven brush contours, big round eyes and rows of short brushed strokes for fur or feathers",
        place="a mountain pass inside a folk painting. Blue-green rocks stand up on both sides, a twisted pine leans over the path from the right, peonies and curling clouds fill the gaps, and a round red sun is low behind the peaks",
        footing="from rock to rock along the painted path, brushing the grass",
        light="Flat, warm painted daylight, with paper fibres and dry brush marks visible everywhere. A peony near the lens"),
    "Peranakan tile": dict(
        body="its body is raised glazed ceramic relief in soft pink, turquoise, yellow and green, with rounded ridges along its fur or feathers and glossy pooled colour between them",
        place="a courtyard of glazed tiles that has grown into a garden. Raised peonies and curling leaves stand up from the tiled floor and walls as tall as trees; tiled arches lead back into the distance; one tall pink petal curves across the right",
        footing="low over the glazed floor, with its reflection sliding across the tiles",
        light="Bright tropical side light and wet highlights on the glaze. A glazed leaf out of focus near the lens"),
    "Nyonya beadwork": dict(
        body="its body is covered in close curved rows of tiny glass beads in bright pink, turquoise, yellow and green, with gold beads along the edges and hard parts",
        place="a flower meadow made of glass beads. The ground rolls away in close rows of tiny beads, beaded peonies and leaves stand up on both sides like bushes, and strands of beads arch overhead and down to the right",
        footing="just over the beaded ground, scattering a few loose beads",
        light="Sun behind the beads, so that thousands of small points of light sparkle. Large blurred beads near the lens"),
    "Javanese batik": dict(
        body="its body is soft dyed cotton in ochre, brown and indigo, with its markings drawn in fine cream wax-resist lines and rows of dots, and faint wax crackle",
        place="a country of hanging and folded batik cloth. Tall folds rise like cliffs on both sides, covered in curling clouds, vines and leaves in cream line; the cloth ground rolls into the distance, and a deep fold opens on the right",
        footing="low over a ridge of cloth, which ripples below it",
        light="Warm late light through the cotton, with the wax lines glowing. A soft fold of cloth near the lens"),
    "Thai Benjarong": dict(
        body="its body is white porcelain covered in fine enamel bands of red, green, yellow and blue, with every curl or feather outlined in raised gold",
        place="a terrace among giant Benjarong bowls and covered jars. They rise on both sides like pavilions, banded with tiny enamel flowers and flame shapes; the polished gold floor runs between them, and a great gilded bowl lip curves across the right",
        footing="low over the polished gold floor, with a clear reflection below",
        light="Rich warm light and small gold highlights. A gilded rim out of focus near the lens"),
    "Wayang kulit": dict(
        body="its body is thin painted hide, pierced all over with fine lace patterns, with visible joints at the limbs or wings, and lamp light shining through every opening",
        place="the lit shadow stage of a Javanese theatre. A wide cream cotton screen glows behind the subject, a tall pierced leaf-shaped mountain stands on the left, layered shadows of trees and clouds fall on the cloth, and the wooden edge of the screen stands on the right",
        footing="along the lower edge of the screen, with its lace shadow moving on the cloth beside it. No rods, strings or hands",
        light="A single oil lamp gives a warm bright centre and dark amber corners. A pierced leaf in silhouette near the lens"),
    "Vietnamese lacquer": dict(
        body="its body is deep red and brown lacquer, with its markings in crushed white eggshell and gold leaf and edges rubbed back to show the layers",
        place="a lotus pond at dusk made of polished lacquer. The still surface is dark red-black and mirror smooth, lotus leaves in gold and eggshell stand up on both sides, bamboo of inlaid shell closes the far bank, and a bright reflection lies on the right",
        footing="low over the lacquer water, with a gold ring spreading where it touches",
        light="Low red-gold light with deep polished reflections. A lotus leaf out of focus near the lens"),
    "Đông Hồ": dict(
        body="its body is a folk woodblock print on sparkling shell-dusted paper, with thick dark outlines and flat brick red, yellow, green and indigo shapes",
        place="a village yard inside a folk print. Banana leaves and bamboo stand on both sides, thatched roofs and haystacks step back into the distance in flat colour, and the freshly printed sheet curls up on the right",
        footing="along the printed earth path, with a small printed puff of dust behind",
        light="Even daylight, with the shell dust sparkling across all the paper. A large printed leaf near the lens"),
    "Songket": dict(
        body="its body is dark red silk woven with raised gold weft, with fur or feathers in small stepped gold patterns and loose gold threads at the edges",
        place="a valley of heavy songket cloth. Dark red silk rolls into the distance like dunes, tall gold bamboo-shoot triangles stand up along the folds on both sides like trees, gold threads stretch overhead, and one thread stands up in a wide loop on the right",
        footing="low over a fold of silk, which dips below it",
        light="Warm evening light that catches each gold thread. A blurred gold tassel near the lens"),
}
PARTS = ('body', 'place', 'footing', 'light')


def staging(name, material):
    """A place for every world. A craft outside the library gets a complete one built from its own material."""
    return dict(STAGING.get(name) or dict(
        body=f"its whole body is {material}, worked in small real detail, with its own markings carried over in that material",
        place=f"a wide landscape built entirely from {material}. The ground, the shapes standing up on both sides and the far distance are all made of it, larger than the subject, with an opening in it on the right",
        footing="on that surface, which bends, marks or reflects under it",
        light="Directional light that shows the depth and texture of the material. One piece of the place is out of focus near the lens"))


PROFILES = {
    "Japan": dict(subject="round cream rabbit kit with two long upright ears and a small round tail", anchor="a plain vermilion dot on the right shoulder",
                  driver="a red temari ball with cream chrysanthemum stitching",
                  sources=["Chōjū Giga animal scroll, 12th century", "Hokusai, Under the Wave off Kanagawa, c. 1830",
                           "Itō Jakuchū, Rooster and Hen, 18th century"],
                  finish="come out on the first surface in the opening pose",
                  # One vivid colour each for the mark and the prop lets the edit follow them.
                  track=dict(anchor='#E34234', driver='#C8102E')),
    "Korea": dict(subject="round orange tiger cub with dark stripes, round eyes, small round ears and a curled tail", anchor="a five-colour obangsaek cord tied at the throat",
                  driver="a round embroidered lucky pouch in red silk",
                  sources=["Tiger and Magpies, Joseon dynasty", "Sipjangsaeng ten longevity symbols",
                           "Grass and Insects, attributed to Shin Saimdang, 16th century"],
                  finish="come through a square seal-shaped frame into the opening pose"),
    "Southeast Asia": dict(subject="round young phoenix with a swept crest, small rounded wings and three long curling tail feathers", anchor="a tiny gold bell at the throat",
                  driver="a small ring of woven jasmine and red flowers",
                  sources=["Nyonya phoenix and peony", "Javanese wayang kulit silhouettes",
                           "Vietnamese Đông Hồ pig and rooster", "Malay songket"],
                  finish="pass through the heart of a Peranakan peony rosette into the opening pose"),
}
FINISHES = {
    'Singapore':'return to the peony at the heart of a Peranakan tile',
    'Malaysia':'draw the opening motif in the gold weft of a songket border',
    'Indonesia':'fold the shadow back into the lit wayang screen',
    'Thailand':'circle back along the enamel border of a Benjarong bowl',
    'Vietnam':'lift the Đông Hồ printing block to reveal the original pose',
}


def profile(region,country):
    if region not in PROFILES:
        raise ValueError('Choose Japan, Korea or Southeast Asia.')
    p=PROFILES[region].copy()
    if country:
        if region!='Southeast Asia' or country not in FINISHES:
            raise ValueError('Choose a supported Southeast Asian ending.')
        p['finish']=FINISHES[country]
    return p
