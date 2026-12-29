-- namespace OmnispaceInputReceipt
OmnispaceInputReceipt = {}
include("callable")

local sequence = 0
local previousMousePosition
local mouseSampleElapsed = 0
local captureEnabled = false
local keyMap = {}
if onClient() then
    keyMap = {
        W = KeyboardKey._W,
        A = KeyboardKey._A,
        S = KeyboardKey._S,
        D = KeyboardKey._D,
        Q = KeyboardKey._Q,
        E = KeyboardKey._E,
        R = KeyboardKey._R,
        F = KeyboardKey._F,
        SPACE = KeyboardKey.Space,
        SHIFT = KeyboardKey.LShift,
        CTRL = KeyboardKey.LControl,
        ALT = KeyboardKey.LAlt,
        TAB = KeyboardKey.Tab,
        ESC = KeyboardKey.Escape,
        ENTER = KeyboardKey.Return,
        ["0"] = KeyboardKey._0,
        ["1"] = KeyboardKey._1,
        ["2"] = KeyboardKey._2,
        ["3"] = KeyboardKey._3,
        ["4"] = KeyboardKey._4,
        ["5"] = KeyboardKey._5,
        ["6"] = KeyboardKey._6,
        ["7"] = KeyboardKey._7,
        ["8"] = KeyboardKey._8,
        ["9"] = KeyboardKey._9,
    }
end

local function send(kind, name, down, controlAction)
    sequence = sequence + 1
    invokeServerFunction("receiveInputReceipt", {
        sequence = sequence,
        kind = kind,
        name = name,
        down = down == true,
        control_action = controlAction or "",
    })
end

function OmnispaceInputReceipt.initialize()
end

function OmnispaceInputReceipt.getUpdateInterval()
    return 0
end

function OmnispaceInputReceipt.updateClient(timeStep)
    if not captureEnabled then return end
    mouseSampleElapsed = mouseSampleElapsed + timeStep
    local keyboard = Keyboard()
    for name, key in pairs(keyMap) do
        local down, up = false, false
        pcall(function() down = keyboard:keyDown(key) == true end)
        pcall(function() up = keyboard:keyUp(key) == true end)
        if down then send("key_down", name, true, "") end
        if up then send("key_up", name, false, "") end
    end

    for button = 1, 3 do
        local down, up = false, false
        pcall(function() down = Mouse():mouseDown(button) == true end)
        pcall(function() up = Mouse():mouseUp(button) == true end)
        if down then
            send("button_down", tostring(button), true, "fire_or_ui")
        end
        if up then
            send("button_up", tostring(button), false, "fire_or_ui")
        end
    end

    if mouseSampleElapsed >= 0.05 then
        mouseSampleElapsed = 0
        local position = Mouse().position
        if previousMousePosition
            and (position.x ~= previousMousePosition.x
                or position.y ~= previousMousePosition.y) then
            send(
                "mouse_move",
                tostring(math.floor(position.x)) .. "," .. tostring(math.floor(position.y)),
                true,
                GameInput().isSteeringEnabled and "aim" or "pointer")
        end
        previousMousePosition = position
    end
end

function OmnispaceInputReceipt.enableCapture(enabled)
    if onServer() then
        local player = Player()
        if not player then return false end
        invokeClientFunction(player, "enableCapture", enabled == true)
        return true
    end
    captureEnabled = enabled == true
    return true
end

function OmnispaceInputReceipt.resetCapture(enabled)
    if onServer() then return false end
    sequence = 0
    previousMousePosition = nil
    mouseSampleElapsed = 0
    captureEnabled = enabled == true
    return true
end

function OmnispaceInputReceipt.beginCapture(episodeId)
    if not onServer() then return false end
    local player = Player()
    if not player then return false end
    player:setValue("omnispace.input_receipt.latest_sequence", 0)
    invokeClientFunction(player, "resetCapture", true)
    return true
end

function OmnispaceInputReceipt.receiveInputReceipt(receipt)
    if not onServer() then return end
    local player = Player(callingPlayer)
    if not player then return end
    local slot = (tonumber(receipt.sequence) or 0) % 64
    local prefix = "omnispace.input_receipt." .. tostring(slot) .. "."
    player:setValue(prefix .. "sequence", receipt.sequence or 0)
    player:setValue(prefix .. "kind", receipt.kind or "")
    player:setValue(prefix .. "name", receipt.name or "")
    player:setValue(prefix .. "down", receipt.down == true)
    player:setValue(prefix .. "control_action", receipt.control_action or "")
    player:setValue(
        prefix .. "client_runtime",
        player:getValue("omnispace.client_proof.client_runtime") or 0)
    player:setValue("omnispace.input_receipt.latest_sequence", receipt.sequence or 0)
end

callable(OmnispaceInputReceipt, "receiveInputReceipt")
callable(OmnispaceInputReceipt, "enableCapture")
callable(OmnispaceInputReceipt, "beginCapture")
callable(OmnispaceInputReceipt, "resetCapture")
