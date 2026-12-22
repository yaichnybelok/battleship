from flask import Flask, render_template, jsonify, request
from flask_cors import CORS
import math
import secrets, threading, time
from functools import wraps


boardSize = 10
lock = threading.Lock()
lobbies = {}            # id лобби -> {"players": {...}, "status", "turn", "winner", "finished_at"}
RESTART_DELAY = 10


correctShipAmount = {
        1: 4,
        2: 3,
        3: 2,
        4: 1
    }

#=====================================================================================================

def findGameId(token):
    # в каком лобби сидит игрок с таким ключом, вызывать под lock
    if not token:
        return None
    for game_id, lobby in lobbies.items():
        if token in lobby["players"]:
            return game_id
    return None


def require_player(f):
    @wraps(f)
    def wrapper(*a, **kw):
        token = request.headers.get("X-Player-Token")
        with lock:
            game_id = findGameId(token)
        if game_id is None:
            return jsonify({"error": "unauthorized"}), 401
        return f(token, game_id, *a, **kw)
    return wrapper


def currentLobby(game_id, token):
    # лобби, если оно ещё живо и игрок в нём, вызывать под lock и только после dropFinishedLobbies
    
    lobby = lobbies.get(game_id)
    if lobby is None or token not in lobby["players"]:
        return None
    return lobby

#======================================проверка клеток================================================

def cellChecker(grid):
    for row in range(len(grid)):
            for col in range(len(grid[row])):
                if grid[row][col] == 1:
                    if (row - 1) >= 0 and (row + 1) < boardSize and (col - 1) >= 0 and (col + 1) < boardSize:
                        if not(grid[row - 1 ][col - 1] == 0 and grid[row - 1][col + 1] == 0 and grid[row + 1 ][col - 1] == 0 and grid[row + 1 ][col + 1] == 0):
                            return False
    return True

def shipChecker(grid):
    checkedGrid = [[0 for j in range(len(grid[i]))] for i in range(len(grid))]
    shipAmount = {
        1: 0,
        2: 0,
        3: 0,
        4: 0
    }
    for row in range(len(grid)):
        for col in range(len(grid[row])):
            if grid[row][col] == 1 and checkedGrid[row][col] != 1:
                checkedGrid[row][col] = 1
                length = 1

                c = col + 1
                while c < boardSize and grid[row][c] == 1:
                    length += 1
                    checkedGrid[row][c] = 1
                    c += 1

                r = row + 1
                while r < boardSize and grid[r][col] == 1:
                    length += 1
                    checkedGrid[r][col] = 1
                    r += 1
                    
                if length in shipAmount:
                    shipAmount[length] += 1
                else: return False
    if shipAmount == correctShipAmount:
        return True
    return False

#======================================game===========================================================

def emptyBoard():
    return [[0 for _ in range(boardSize)] for _ in range(boardSize)]

def otherToken(lobby, token):
    # второй игрок этого лобби
    for t in lobby["players"]:
        if t != token:
            return t
    return None

def freeLobbyId():
    # id лобби, где кто-то ждёт соперника, под lock
    for game_id, lobby in lobbies.items():
        if lobby["status"] == "waiting" and len(lobby["players"]) == 1:
            return game_id
    return None

def newLobby():
    return {"players": {}, "status": "waiting", "turn": None,
            "winner": None, "finished_at": None}

def startGame(lobby):
    lobby["status"] = "playing"
    lobby["winner"] = None
    lobby["turn"] = secrets.choice([0, 1])
    lobby["finished_at"] = None

def finishGame(lobby, winner_slot):
    lobby["status"] = "over"
    lobby["winner"] = winner_slot
    lobby["finished_at"] = time.time()

def dropFinishedLobbies():
    # под lock
    now = time.time()
    for game_id in list(lobbies):          # список ключей: удаляем во время перебора
        lobby = lobbies[game_id]
        if (lobby["status"] == "over" and lobby["finished_at"] is not None
                and now - lobby["finished_at"] >= RESTART_DELAY):
            del lobbies[game_id]

def shipCells(fleet, row, col):
    cells = [(row, col)]

    c = col - 1
    while c >= 0 and fleet[row][c] == 1:
        cells.append((row, c)); c -= 1
    c = col + 1
    while c < boardSize and fleet[row][c] == 1:
        cells.append((row, c)); c += 1

    if len(cells) == 1:
        r = row - 1
        while r >= 0 and fleet[r][col] == 1:
            cells.append((r, col)); r -= 1
        r = row + 1
        while r < boardSize and fleet[r][col] == 1:
            cells.append((r, col)); r += 1

    return cells

def applyShot(lobby, token, row, col):
    player = lobby["players"][token]
    target = lobby["players"][otherToken(lobby, token)]

    if target["fleet"][row][col] == 1:
        player["enemy"][row][col] = 2
        target["own"][row][col] = 2

        cells = shipCells(target["fleet"], row, col)
        ship = {"size": len(cells), "cells": [[r, c] for (r, c) in cells]}

        if all(target["own"][r][c] == 2 for (r, c) in cells):
            for (r, c) in cells:
                player["enemy"][r][c] = 3
                target["own"][r][c] = 3
            player["sunk"].append(len(cells))
            result = "kill"
        else:
            result = "hit"

        if all(target["own"][r][c] == 3
               for r in range(boardSize) for c in range(boardSize)
               if target["fleet"][r][c] == 1):
            finishGame(lobby, player["slot"])
    else:
        player["enemy"][row][col] = 4
        target["own"][row][col] = 4
        result = "miss"
        ship = None
        lobby["turn"] = 1 - lobby["turn"]

    shotInfo = {"row": row, "col": col, "result": result, "ship": ship}
    player["last_shot"] = dict(shotInfo, by="you")
    target["last_shot"] = dict(shotInfo, by="enemy")

    return result

def snapshot(game_id, lobby, token):
    p = lobby["players"][token]

    restart_in = None
    if lobby["status"] == "over" and lobby["finished_at"] is not None:
        left = RESTART_DELAY - (time.time() - lobby["finished_at"])
        restart_in = max(0, math.ceil(left))

    return {
        "ok": True,
        "lobby": game_id,
        "slot": p["slot"],
        "players": len(lobby["players"]),
        "status": lobby["status"],
        "your_turn": lobby["status"] == "playing" and p["slot"] == lobby["turn"],
        "own": p["own"],
        "enemy": p["enemy"],
        "sunk_enemy": p["sunk"],
        "winner": lobby["winner"],
        "restart_in": restart_in,
        "last_shot": p["last_shot"]
    }

def validShape(data):
    return (isinstance(data, list) and len(data) == boardSize
            and all(isinstance(row, list) and len(row) == boardSize for row in data))

#======================================routes=========================================================

app = Flask(__name__)
CORS(app)

# основная страница(список лобби)
@app.route("/")
def home():
    return render_template('lobbies.html')

# страница с игрой
@app.route("/game")
def game():
    return render_template('index.html')

# получение списка лобби
@app.route("/api/lobbies", methods=["GET"])
def getLobbies():
    with lock:
        dropFinishedLobbies()
        lobbyList = []
        for i in lobbies:
            lobbyList.append({"id": i, "players": len(lobbies[i]["players"])})
        return jsonify(lobbyList)


# получение токена
@app.route("/api/join", methods=["POST"])
def join():
    data = request.get_json(silent=True)

    if not validShape(data) or not cellChecker(data) or not shipChecker(data):
        return jsonify({"error": "invalid_ships"}), 409

    with lock:
        dropFinishedLobbies()

        game_id = request.args.get("lobby") or freeLobbyId()

        if game_id is None:                       # свободных нет - создаём новое
            game_id = secrets.token_urlsafe(6)
            lobbies[game_id] = newLobby()
            lobby = lobbies[game_id]
        else:
            lobby = lobbies.get(game_id)
            if lobby is None:                     # лобби уже удалили
                return jsonify({"error": "lobby_not_found"}), 404
            if lobby["status"] != "waiting" or len(lobby["players"]) >= 2:
                return jsonify({"error": "lobby_full"}), 409

        token = secrets.token_urlsafe(32)
        slot = len(lobby["players"])
        lobby["players"][token] = {
            "slot": slot,
            "fleet": data,                      # расстановка(сопернику не отдаётся!!!!)
            "own": [row[:] for row in data],    # своё поле
            "enemy": emptyBoard(),              # что игрок знает о чужом поле
            "sunk": [],                         # размеры убитых кораблей
            "last_shot": None
        }
        if len(lobby["players"]) == 2:
            startGame(lobby)

        return jsonify({"token": token, "slot": slot, "lobby": game_id})

# проверка токена + текущее состояние игры
@app.route("/api/state", methods=["GET"])
@require_player
def state(token, game_id):
    with lock:
        dropFinishedLobbies()
        lobby = currentLobby(game_id, token)
        if lobby is None:                       # лобби уже удалено по времени
            return jsonify({"error": "unauthorized"}), 401
        return jsonify(snapshot(game_id, lobby, token))

# выстрел
@app.route("/api/shoot", methods=["POST"])
@require_player
def shoot(token, game_id):
    data = request.get_json(silent=True) or {}
    row = data.get("row")
    col = data.get("col")

    if type(row) is not int or type(col) is not int:
        return jsonify({"error": "bad_coords"}), 400
    if not (0 <= row < boardSize and 0 <= col < boardSize):
        return jsonify({"error": "bad_coords"}), 400

    with lock:
        dropFinishedLobbies()
        lobby = currentLobby(game_id, token)
        if lobby is None:
            return jsonify({"error": "unauthorized"}), 401
        if lobby["status"] != "playing":
            return jsonify({"error": "not_playing"}), 409

        player = lobby["players"][token]
        if player["slot"] != lobby["turn"]:
            return jsonify({"error": "not_your_turn"}), 409
        if player["enemy"][row][col] != 0:
            return jsonify(snapshot(game_id, lobby, token))

        applyShot(lobby, token, row, col)
        return jsonify(snapshot(game_id, lobby, token))

if __name__ == "__main__":
    app.run(host='0.0.0.0', port=8222)
