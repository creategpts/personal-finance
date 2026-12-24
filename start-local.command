#!/bin/zsh
cd "${0:A:h}"

lsof -ti tcp:8000 -ti tcp:5180 | xargs kill 2>/dev/null

(
  cd backend
  exec venv/bin/python -m uvicorn app.main:app --port 8000
) &
BACK=$!
(cd frontend && exec npm run dev -- --port 5180 --strictPort) &
FRONT=$!
trap 'kill $BACK $FRONT 2>/dev/null; exit' INT TERM HUP EXIT

until curl -s -o /dev/null localhost:5180 && curl -s -o /dev/null localhost:8000/api/health; do sleep 0.5; done
open http://localhost:5180
echo "\nFinanzas en http://localhost:5180 — cierra esta ventana o pulsa Ctrl+C para pararla."
wait
