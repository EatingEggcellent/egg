cd C:\Eggcellent
start cloudflared tunnel run eggcellent
waitress-serve --port=5000 --threads=8 app:app