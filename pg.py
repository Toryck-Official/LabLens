import asyncio


async def agent(queue):
    await asyncio.sleep(1)
    await queue.put("开始调用模型")

    await asyncio.sleep(2)
    await queue.put("正在查询订单")

    await asyncio.sleep(1)
    await queue.put("订单查询成功")

    await queue.put(None)


async def frontend(queue):
    while True:
        event = await queue.get()

        if event is None:
            break

        print(f"前端收到：{event}")


async def main():
    queue = asyncio.Queue()

    await asyncio.gather(
        agent(queue),
        frontend(queue)
    )


asyncio.run(main())