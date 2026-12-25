# Pubblica ponte.json e le copie numerate nel ramo «live», sempre in un solo commit (così il repo non cresce)
set -e
cd live
git add -A .
if git rev-parse -q --verify HEAD > /dev/null; then git commit -q --amend -m "Ponte live"; else git commit -q -m "Ponte live"; fi
git push -q -f origin live
