let items = []       //{ title: 'id лобби', players: кол во игроков }

//===========================================================================================

async function getLobbies() {
  try {
    const response = await fetch('/api/lobbies')
    const data = await response.json()
    items = data
    console.log(data)

  } catch (error) {
    console.error(error)
  }
}

//===========================================================================================

function render() {
  container.innerHTML = ''

  items.forEach((item) => {
    const card = document.createElement('div')
    card.className = 'card'

    const title = document.createElement('h3')
    title.textContent = item.id

    const info = document.createElement('p')
    info.textContent = `Игроков: ${item.players}`

    const btn = document.createElement('button')
    btn.className = 'join-btn'
    btn.textContent = 'Присоединиться'
    btn.disabled = item.players >= 2                 // в идущую партию не пускаем
    btn.addEventListener('click', () => {
      window.location.href = '/game?lobby=' + encodeURIComponent(item.id)
    })

    card.append(title, info, btn, document.createElement('hr'))
    container.appendChild(card)
  })
}

//===========================================================================================

const container = document.getElementById('lobbies_container')

function addCard() {
  // добавить возможность создать лобби
  render()
}

getLobbies().then(render)
