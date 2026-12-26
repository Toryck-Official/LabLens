from time import monotonic, sleep

import httpx2


def check_connections():
    with httpx2.Client(base_url="http://127.0.0.1:18787/api/", trust_env=False,
                       headers={"X-LabLens": "1"}) as client:
        response = client.post("sessions", json={"title": "连接检测"})
        response.raise_for_status()
        path = "sessions/" + response.json()["id"]
        endpoint = path + "/run"
        assert client.post(endpoint, json={"message": " "}).status_code == 422
        assert client.post(endpoint, json={"message": "1+1", "file": "../.env"}).status_code == 404
        question = {"message": "请计算 18 乘以 16"}
        with client.stream("POST", endpoint, json=question) as stream:
            stream.raise_for_status()
            assert stream.headers["content-type"].startswith("text/event-stream")
            reader = stream.iter_bytes()
            next(reader)
            assert client.post(endpoint, json=question).status_code == 409
            assert client.delete(path).status_code == 409

        deadline = monotonic() + 5
        while True:
            assert client.get(path).json() == []
            response = client.delete(path)
            if response.status_code == 200:
                break
            assert response.status_code == 409 and monotonic() < deadline
            sleep(0.05)
        assert client.get(path).status_code == 404
        print("参数校验、文件范围、并发限制和断开连接后的资源释放通过")


if __name__ == "__main__":
    check_connections()
