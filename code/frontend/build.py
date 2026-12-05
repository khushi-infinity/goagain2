import pathlib
root = pathlib.Path(__file__).parent / 'src'
css = (root / 'styles.css').read_text()
js = '\n'.join(p.read_text() for p in sorted((root / 'js').glob('*.js')))
html = (root / 'index.template.html').read_text().replace('/*__CSS__*/', css).replace('/*__JS__*/', js)
out = pathlib.Path(__file__).parent / 'dist'; out.mkdir(exist_ok=True)
(out / 'synthforge.html').write_text(html)
print('built', len(html)//1024, 'KB')
