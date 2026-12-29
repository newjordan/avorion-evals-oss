-- namespace OmnispaceEventRecorder
OmnispaceEventRecorder = {}
include("callable")

local episodeId = ""
local sequence = 0
local events = {}
local last = {}
local lastControl = {}

local function append(kind, payload)
    sequence = sequence + 1
    table.insert(events, {
        sequence = sequence,
        episode_id = episodeId,
        kind = kind,
        payload = payload or {},
        server_runtime = Server().runtime,
    })
end

local function current()
    local entity = Entity()
    if not entity then return {} end
    local position = entity.translationf
    local velocity = vec3()
    pcall(function() velocity = Velocity(entity.index).velocity end)
    if not velocity then velocity = vec3() end
    return {
        position = {position.x, position.y, position.z},
        velocity = {velocity.x, velocity.y, velocity.z},
        hull = entity.durability,
        shield = entity.shieldDurability,
    }
end

local function controlState()
    local entity = Entity()
    if not entity then return {} end
    local control = ControlUnit(entity.index)
    if not control then return {} end
    local firingSeat0 = false
    local firingSeat1 = false
    pcall(function() firingSeat0 = control:isFiring(0) == true end)
    pcall(function() firingSeat1 = control:isFiring(1) == true end)
    return {
        auto_pilot = control.autoPilotEnabled == true,
        has_pilot = control.hasPilot == true,
        desired_velocity = control.desiredVelocity or 0,
        boosting = control.isBoosting == true,
        drifting = control.isDrifting == true,
        strafing = control.isStrafing == true,
        turning = control.isTurning == true,
        firing = firingSeat0 or firingSeat1,
    }
end

local function changed(left, right)
    for key, value in pairs(left or {}) do
        if right[key] ~= value then return true end
    end
    for key, value in pairs(right or {}) do
        if left[key] ~= value then return true end
    end
    return false
end

function OmnispaceEventRecorder.initialize(id)
    if not onServer() then return end
    episodeId = tostring(id or Entity():getValue("omnispace.episode_id") or "")
    last = current()
    lastControl = controlState()
    Entity():registerCallback("onShotFired", "onShotFired")
    Entity():registerCallback("onShotHit", "onShotHit")
    Entity():registerCallback("onDamaged", "onDamaged")
    append("recorder_started", {entity_id = tostring(Entity().id)})
end

function OmnispaceEventRecorder.beginEpisode(id)
    if not onServer() then return false end
    episodeId = tostring(id or "")
    sequence = 0
    events = {}
    last = current()
    lastControl = controlState()
    append("recorder_started", {entity_id = tostring(Entity().id)})
    return episodeId ~= ""
end

function OmnispaceEventRecorder.getUpdateInterval()
    return 0.05
end

function OmnispaceEventRecorder.updateServer(timeStep)
    local now = current()
    if now.hull ~= last.hull then
        append("hull_changed", {before = last.hull, after = now.hull})
    end
    if now.shield ~= last.shield then
        append("shield_changed", {before = last.shield, after = now.shield})
    end
    if now.position[1] ~= last.position[1]
        or now.position[2] ~= last.position[2]
        or now.position[3] ~= last.position[3] then
        append("transform_sample", now)
    end
    local control = controlState()
    if changed(lastControl, control) then
        append("control_state", control)
    end
    last = now
    lastControl = control
end

function OmnispaceEventRecorder.onShotFired(entityId)
    append("weapon_fired", {weapon_entity_id = tostring(entityId)})
end

function OmnispaceEventRecorder.onShotHit(objectIndex, shooterIndex, location)
    append("shot_hit", {
        object_id = tostring(objectIndex),
        shooter_id = tostring(shooterIndex),
        location = location and {location.x, location.y, location.z} or {},
    })
end

function OmnispaceEventRecorder.onDamaged(
    objectIndex, amount, inflictor, damageSource, damageType)
    append("damage", {
        object_id = tostring(objectIndex),
        amount = tonumber(amount) or 0,
        inflictor_id = tostring(inflictor),
        source = tostring(damageSource),
        damage_type = tostring(damageType),
    })
end

function OmnispaceEventRecorder.recordNativeEvent(kind, payload)
    if not onServer() then return false end
    append(tostring(kind or "unknown"), payload)
    return true
end

function OmnispaceEventRecorder.drain(afterSequence)
    local result = {}
    local minimum = tonumber(afterSequence) or 0
    for _, event in ipairs(events) do
        if event.sequence > minimum then table.insert(result, event) end
    end
    return result
end

callable(OmnispaceEventRecorder, "recordNativeEvent")
callable(OmnispaceEventRecorder, "drain")
callable(OmnispaceEventRecorder, "beginEpisode")
