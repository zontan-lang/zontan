local counter = 0
request = function()
    counter = counter + 1
    local key = counter % 100
    if counter % 2 == 0 then
        return wrk.format("GET", "/get/" .. key)
    end
    return wrk.format("GET", "/inc/" .. key)
end
