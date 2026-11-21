#!/bin/bash
# Sube el contenido de una carpeta a la rama main de otro repo, con una llave de
# despliegue (deploy key). Si no cambió nada, no crea commit ni publica.
# Uso: subir.sh <carpeta> <repo-ssh> "<mensaje>" "<autor>" "<correo del autor>"
# La llave privada llega en la variable LLAVE (un secreto de GitHub Actions).
set -euo pipefail
carpeta=$1 repo=$2 mensaje=$3 autor=$4 correo=$5
llave=$(mktemp); trap 'rm -f "$llave"' EXIT
printf '%s\n' "$LLAVE" > "$llave"; chmod 600 "$llave"
mkdir -p ~/.ssh && ssh-keyscan github.com >> ~/.ssh/known_hosts 2>/dev/null
export GIT_SSH_COMMAND="ssh -i $llave -o IdentitiesOnly=yes"
destino=$(mktemp -d)
git clone -q "$repo" "$destino"
rsync -a --delete --exclude .git "$carpeta"/ "$destino"/
cd "$destino"
git add -A
if git diff --cached --quiet; then
  echo "Sin cambios en $repo: no se publica."
  exit 0
fi
git -c user.name="$autor" -c user.email="$correo" commit -q -m "$mensaje"
git push -q origin HEAD:main
echo "Publicado en $repo."
