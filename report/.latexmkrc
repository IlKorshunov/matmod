# Печатные таблицы и рабочие файлы LaTeX остаются в generated/.
$out_dir = 'generated/latex';
$out2_dir = '.';
system("python3 build_tables.py") == 0 or die "Could not prepare report tables";
