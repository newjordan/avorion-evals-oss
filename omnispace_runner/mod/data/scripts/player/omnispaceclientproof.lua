-- namespace OmnispaceClientProof
OmnispaceClientProof = {}
include("callable")

local observationId = ""
local nonce = ""
-- What the SERVER asked us to report. Kept only for diagnosis: it is an
-- assertion by the caller, so it must never be the value a verifier reads.
local requestedUiState = "gameplay"
local clientRuntime = 0
local timeSinceHeartbeat = 0
local heartbeatSequence = 0
local fiducialPattern = string.rep(".", 64)
-- Incremented by the HUD render callback and reported verbatim. Two
-- consecutive heartbeats with the SAME value mean the client drew no HUD
-- frames in between: it is on a loading screen (Avorion's
-- pressSpaceInLoadingScreen parks a fully-loaded client there), so the picture
-- is black and the fiducial is not being painted. Every other client signal --
-- player.craft, steering, sector, ui_state -- keeps reporting the truth in that
-- state, which is why a black frame used to arrive with a perfect identity
-- join and no way to tell why.
local hudRenderCount = 0

local function craftId()
    local player = Player()
    if not player or not player.craft then return "" end
    return tostring(player.craft.id)
end

-- ui_state is DERIVED from what this client is actually doing, not echoed
-- back from prepareObservation. It used to be the echo, which made the
-- "ui_state == gameplay" check in every verifier tautological: the runner
-- asked for "gameplay", the client repeated "gameplay", and a DLC modal
-- covering the screen answered exactly the same way. Avorion's in-canvas
-- dialogs take input focus and drop craft steering, so steering is the honest
-- signal that the picture on screen is a flown craft.
local function derivedUiState(steeringEnabled)
    local player = Player()
    if not player or not player.craft then return "loading" end
    if steeringEnabled then return "gameplay" end
    return "interaction"
end

local function heartbeat()
    local player = Player()
    if not player then return end
    heartbeatSequence = heartbeatSequence + 1
    local x, y = Sector():getCoordinates()
    local steeringEnabled = false
    local mouseSteeringEnabled = false
    local showMouse = false
    local mouseX, mouseY = 0, 0
    pcall(function()
        steeringEnabled = GameInput().isSteeringEnabled == true
        mouseSteeringEnabled = GameInput().isMouseSteeringEnabled == true
        showMouse = GameInput():getShowMouse() == true
        local position = Mouse().position
        mouseX, mouseY = position.x, position.y
    end)
    invokeServerFunction("receiveHeartbeat", {
        sequence = heartbeatSequence,
        episode_id = tostring(player:getValue("omnispace.episode_id") or ""),
        player_id = tostring(player.index),
        controlled_entity_id = craftId(),
        camera_entity_id = steeringEnabled and craftId() or "",
        sector_x = x,
        sector_y = y,
        client_runtime = clientRuntime,
        observation_id = observationId,
        nonce = nonce,
        ui_state = derivedUiState(steeringEnabled),
        requested_ui_state = requestedUiState,
        steering_enabled = steeringEnabled,
        mouse_steering_enabled = mouseSteeringEnabled,
        show_mouse = showMouse,
        mouse_x = mouseX,
        mouse_y = mouseY,
        hud_render_count = hudRenderCount,
    })
end

function OmnispaceClientProof.initialize()
    if onClient() then
        -- onPostRenderHud, NOT onPreRenderHud. The fiducial lives in the
        -- top-right inset, which is exactly where Avorion draws its own HUD
        -- icon bar (map / mail / inventory / ...) whenever the mouse is free.
        -- Drawn *before* the HUD, those icons paint over the nonce cells and a
        -- correctly-issued nonce decodes one bit wrong -- a false negative that
        -- looks like a broken alignment proof. The engine documents
        -- onPostRenderHud as "all render calls that should overlay the HUD",
        -- so the proof block is the last thing painted.
        Player():registerCallback("onPostRenderHud", "onPostRenderHud")
    end
end

function OmnispaceClientProof.onPostRenderHud()
    hudRenderCount = hudRenderCount + 1
    if #fiducialPattern ~= 64 then return end
    local resolution = getResolution()
    local left, top, cell = resolution.x - 92, 8, 10
    local renderer = UIRenderer()
    for row = 0, 7 do
        for column = 0, 7 do
            local character = fiducialPattern:sub(
                row * 8 + column + 1, row * 8 + column + 1)
            local color = character == "#" and ColorRGB(1, 1, 1) or ColorRGB(0, 0, 0)
            local lower = vec2(left + column * cell, top + row * cell)
            renderer:renderRect(lower, lower + vec2(cell, cell), color, 0)
        end
    end
    renderer:display()
end

function OmnispaceClientProof.updateClient(timeStep)
    clientRuntime = clientRuntime + timeStep
    timeSinceHeartbeat = timeSinceHeartbeat + timeStep
    if timeSinceHeartbeat >= 0.1 then
        timeSinceHeartbeat = 0
        heartbeat()
    end
end

function OmnispaceClientProof.setObservation(id, value, state, encodedFiducial)
    observationId = tostring(id or "")
    nonce = tostring(value or "")
    requestedUiState = tostring(state or "gameplay")
    local encoded = tostring(encodedFiducial or "")
    if #encoded == 64 and not encoded:find("[^.#]") then
        fiducialPattern = encoded
    end
end

function OmnispaceClientProof.prepareObservation(id, value, state, fiducial)
    if not onServer() then return false end
    local player = Player()
    if not player then return false end
    invokeClientFunction(
        player, "setObservation", tostring(id or ""), tostring(value or ""),
        tostring(state or "gameplay"), tostring(fiducial or ""))
    return true
end

function OmnispaceClientProof.receiveHeartbeat(proof)
    if not onServer() then return end
    local player = Player(callingPlayer)
    if not player then return end
    local oldSequence = player:getValue("omnispace.client_proof.sequence") or 0
    player:setValue("omnispace.client_proof.previous_sequence", oldSequence)
    player:setValue(
        "omnispace.client_proof.previous_observation_id",
        player:getValue("omnispace.client_proof.observation_id") or "")
    player:setValue(
        "omnispace.client_proof.previous_nonce",
        player:getValue("omnispace.client_proof.nonce") or "")
    player:setValue(
        "omnispace.client_proof.previous_craft_id",
        player:getValue("omnispace.client_proof.controlled_entity_id") or "")
    player:setValue(
        "omnispace.client_proof.previous_episode_id",
        player:getValue("omnispace.client_proof.episode_id") or "")
    player:setValue(
        "omnispace.client_proof.previous_player_id",
        player:getValue("omnispace.client_proof.player_id") or "")
    player:setValue(
        "omnispace.client_proof.previous_camera_entity_id",
        player:getValue("omnispace.client_proof.camera_entity_id") or "")
    player:setValue(
        "omnispace.client_proof.previous_sector_x",
        player:getValue("omnispace.client_proof.sector_x") or 0)
    player:setValue(
        "omnispace.client_proof.previous_sector_y",
        player:getValue("omnispace.client_proof.sector_y") or 0)
    player:setValue(
        "omnispace.client_proof.previous_client_runtime",
        player:getValue("omnispace.client_proof.client_runtime") or 0)
    player:setValue(
        "omnispace.client_proof.previous_ui_state",
        player:getValue("omnispace.client_proof.ui_state") or "")
    player:setValue(
        "omnispace.client_proof.previous_steering_enabled",
        player:getValue("omnispace.client_proof.steering_enabled") == true)
    player:setValue(
        "omnispace.client_proof.previous_mouse_steering_enabled",
        player:getValue("omnispace.client_proof.mouse_steering_enabled") == true)
    player:setValue(
        "omnispace.client_proof.previous_show_mouse",
        player:getValue("omnispace.client_proof.show_mouse") == true)
    player:setValue(
        "omnispace.client_proof.previous_mouse_x",
        player:getValue("omnispace.client_proof.mouse_x") or 0)
    player:setValue(
        "omnispace.client_proof.previous_mouse_y",
        player:getValue("omnispace.client_proof.mouse_y") or 0)
    player:setValue(
        "omnispace.client_proof.previous_hud_render_count",
        player:getValue("omnispace.client_proof.hud_render_count") or 0)

    player:setValue("omnispace.client_proof.sequence", proof.sequence or 0)
    player:setValue("omnispace.client_proof.episode_id", proof.episode_id or "")
    player:setValue("omnispace.client_proof.player_id", proof.player_id or "")
    player:setValue(
        "omnispace.client_proof.controlled_entity_id",
        proof.controlled_entity_id or "")
    player:setValue(
        "omnispace.client_proof.camera_entity_id",
        proof.camera_entity_id or "")
    player:setValue("omnispace.client_proof.sector_x", proof.sector_x or 0)
    player:setValue("omnispace.client_proof.sector_y", proof.sector_y or 0)
    player:setValue(
        "omnispace.client_proof.client_runtime",
        proof.client_runtime or 0)
    player:setValue(
        "omnispace.client_proof.observation_id",
        proof.observation_id or "")
    player:setValue("omnispace.client_proof.nonce", proof.nonce or "")
    player:setValue("omnispace.client_proof.ui_state", proof.ui_state or "")
    player:setValue(
        "omnispace.client_proof.requested_ui_state",
        proof.requested_ui_state or "")
    player:setValue(
        "omnispace.client_proof.steering_enabled",
        proof.steering_enabled == true)
    player:setValue(
        "omnispace.client_proof.mouse_steering_enabled",
        proof.mouse_steering_enabled == true)
    player:setValue("omnispace.client_proof.show_mouse", proof.show_mouse == true)
    player:setValue("omnispace.client_proof.mouse_x", proof.mouse_x or 0)
    player:setValue("omnispace.client_proof.mouse_y", proof.mouse_y or 0)
    player:setValue(
        "omnispace.client_proof.hud_render_count", proof.hud_render_count or 0)
end

callable(OmnispaceClientProof, "setObservation")
callable(OmnispaceClientProof, "prepareObservation")
callable(OmnispaceClientProof, "receiveHeartbeat")
